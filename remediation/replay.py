"""Explicit isolated experiment using the existing synthetic publication model."""
from simulator.replay import replay


def evaluate(package):
    """Run only the known local simulator, with no live or retrieved code execution."""
    result = replay(package['investigation'])
    package['counterfactual'] = result
    package['trace'].append({'stage':'isolated_counterfactual','trials':len(result['trials']),
                             'evidence_ids':result['evidence_ids'],'limitation':result['limitation']})
    return package
