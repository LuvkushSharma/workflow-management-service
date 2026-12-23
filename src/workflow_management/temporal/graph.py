"""Deterministic graph interpreter; external actions belong in activities."""
from datetime import timedelta
from temporalio import workflow
from temporalio.exceptions import ApplicationError


def evaluate(group, data):
    checks = []
    for rule in group.get('rules', []):
        if 'rules' in rule:
            checks.append(evaluate(rule, data))
            continue
        value = data
        for key in rule.get('field', '').split('.'):
            value = value.get(key) if isinstance(value, dict) else None
        expected = rule.get('value')
        op = rule.get('operator', 'equals')
        if op == 'equals': result = value == expected
        elif op == 'not_equals': result = value != expected
        elif op == 'exists': result = value is not None
        elif op == 'contains': result = isinstance(value, (str, list)) and expected in value
        elif op == 'greater_than': result = isinstance(value, (int, float)) and isinstance(expected, (int, float)) and value > expected
        else: raise ValueError('Unsupported condition operator')
        checks.append(result)
    return any(checks) if group.get('operator') == 'OR' else all(checks)


def validate_executable(definition, child_definitions=None):
    nodes = definition['nodes']
    ids = {n['id'] for n in nodes}
    starts = [n for n in nodes if n['type'] == 'manual_trigger']
    if len(starts) != 1: raise ValueError('Exactly one manual trigger is required')
    allowed = {'manual_trigger', 'end', 'condition', 'transform', 'child_workflow'}
    if any(n['type'] not in allowed for n in nodes):
        raise ValueError(
            'This runtime supports trigger, transform, condition, child workflow and end. '
            'Other actions need an isolated runtime adapter.'
        )
    available_children = child_definitions or {}
    for node in nodes:
        if node['type'] == 'child_workflow':
            child_id = node.get('config', {}).get('workflow_id')
            if not child_id or child_id not in available_children:
                raise ValueError('Every child workflow step must target an active workflow')
    seen, visiting = set(), set()
    def visit(node_id):
        if node_id in visiting: raise ValueError('Cycles are not supported')
        if node_id in seen: return
        visiting.add(node_id)
        node = next(n for n in nodes if n['id'] == node_id)
        outgoing = [e for e in definition['edges'] if e['source'] == node_id]
        if node['type'] == 'condition':
            if len(outgoing) != 2 or {e.get('source_handle') for e in outgoing} != {'true', 'false'}:
                raise ValueError('Conditions need true and false branches')
        elif node['type'] != 'end' and len(outgoing) != 1:
            raise ValueError('Every non-condition step needs exactly one next step')
        elif node['type'] == 'end' and outgoing: raise ValueError('End steps cannot have outgoing connections')
        for edge in outgoing:
            if edge['target'] not in ids: raise ValueError('Unknown target')
            visit(edge['target'])
        visiting.remove(node_id)
        seen.add(node_id)
    visit(starts[0]['id'])
    if seen != ids: raise ValueError('Connect all steps to the trigger')


@workflow.defn
class GraphWorkflow:
    @workflow.run
    async def run(self, payload: dict) -> dict:
        graph = payload['definition']
        try: validate_executable(graph, payload.get('child_definitions'))
        except ValueError as exc: raise ApplicationError(str(exc), non_retryable=True)
        data = payload.get('input', {})
        current = next(n['id'] for n in graph['nodes'] if n['type'] == 'manual_trigger')
        history = []
        while current:
            node = next(n for n in graph['nodes'] if n['id'] == current)
            config = node.get('config', {})
            branch = None
            step_input = dict(data)
            if node['type'] == 'transform': data = {**data, **config.get('set', {})}
            if node['type'] == 'condition': branch = str(evaluate(config, data)).lower()
            if node['type'] == 'child_workflow':
                child_id = config['workflow_id']
                child = payload['child_definitions'][child_id]
                data = await workflow.execute_child_workflow(
                    GraphWorkflow.run,
                    {**child, 'input': dict(data)},
                    id=f"{workflow.info().workflow_id}:child:{current}",
                )
            history.append({
                'node_id': current,
                'type': node['type'],
                'branch': branch,
                'input': step_input,
                'output': dict(data),
                'status': 'completed',
            })
            outgoing = [e for e in graph['edges'] if e['source'] == current and (branch is None or e.get('source_handle') == branch)]
            current = outgoing[0]['target'] if outgoing else None
        return {'version': payload['version'], 'steps': history, 'output': data}
