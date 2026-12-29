"""Bounded, incident-agnostic edit search using only the public acceptance example.

Search is separate from full-contract verification. No benchmark labels or
held-out cases are supplied to this module.
"""
import ast
import copy
import json
import math

from .counterfactual import test_source
from .tools import safe_source

MAX_ATTEMPTS=160
MAX_PUBLIC_MATCHES=8


def numbers(value):
    if type(value) in (int,float):
        return [value]
    if isinstance(value,dict): return [x for v in value.values() for x in numbers(v)]
    if isinstance(value,list): return [x for v in value for x in numbers(v)]
    return []


def numeric_values(public):
    inputs=numbers(public['input']); outputs=numbers(public['expected'])
    values=set(range(-6,11)) | set(inputs) | set(outputs)
    # General algebraic inversions from visible examples provide candidate constants.
    for a,b in zip(inputs,outputs):
        values.add(b-a)
        if a: values.add(b/a)
    if isinstance(public['input'],list) and isinstance(public['expected'],list):
        for row,wanted in zip(public['input'],public['expected']):
            if type(wanted) in (int,float):
                for observed in numbers(row):
                    values.add(wanted-observed)
                    if observed: values.add(wanted/observed)
    clean={int(v) if float(v).is_integer() else round(v,6) for v in values if math.isfinite(v) and abs(v)<=10000}
    return sorted(clean,key=lambda v:(abs(v),v))[:55]


def config_edits(source,spec,values):
    current=json.loads(source)
    if not isinstance(current,dict) or spec.get('field') not in current: return
    key=spec['field']
    for value in values:
        if value!=current[key]:
            yield json.dumps(dict(current,**{key:value}),indent=2)+'\n'


def python_edits(source,values):
    tree=ast.parse(source)
    root=tree.body[0] if len(tree.body)==1 else None
    if not isinstance(root,ast.FunctionDef): return
    binary=(ast.Add,ast.Sub,ast.Mult,ast.Div,ast.FloorDiv,ast.Mod)
    comparisons=(ast.Eq,ast.NotEq,ast.Lt,ast.LtE,ast.Gt,ast.GtE)
    nodes=list(ast.walk(tree))
    # Try semantic operator/builtin changes before less targeted constants.
    for index,node in enumerate(nodes):
        replacements=[]
        if isinstance(node,ast.BinOp):
            for op in binary:
                if not isinstance(node.op,op): replacements.append(ast.BinOp(left=node.left,op=op(),right=node.right))
            if isinstance(node.op,(ast.Div,ast.FloorDiv)):
                for precision in range(0,5):
                    replacements.append(ast.Call(func=ast.Name(id='round',ctx=ast.Load()),args=[ast.BinOp(left=node.left,op=ast.Div(),right=node.right),ast.Constant(precision)],keywords=[]))
        elif isinstance(node,ast.Compare) and len(node.ops)==1:
            for op in comparisons:
                if not isinstance(node.ops[0],op): replacements.append(ast.Compare(left=node.left,ops=[op()],comparators=node.comparators))
        elif isinstance(node,ast.Call) and isinstance(node.func,ast.Name):
            if node.func.id in ('min','max'): replacements.append(ast.Call(func=ast.Name(id='max' if node.func.id=='min' else 'min',ctx=ast.Load()),args=node.args,keywords=[]))
            if node.func.id=='round' and node.args:
                for n in range(0,5): replacements.append(ast.Call(func=node.func,args=[node.args[0],ast.Constant(n)],keywords=[]))
        elif isinstance(node,ast.Constant) and type(node.value) in (int,float):
            replacements=[ast.Constant(v) for v in values if v!=node.value]
        for replacement in replacements:
            clone=copy.deepcopy(tree); target=list(ast.walk(clone))[index]
            class Replace(ast.NodeTransformer):
                def visit(self,node):
                    if node is target: return copy.deepcopy(replacement)
                    return super().visit(node)
            changed=Replace().visit(clone)
            yield ast.unparse(ast.fix_missing_locations(changed))+'\n'


def sql_edits(source, public, values):
    import sqlglot
    from sqlglot import exp
    try:
        tree=sqlglot.parse_one(source,read='sqlite')
    except sqlglot.errors.SqlglotError:
        return
    if not isinstance(tree,exp.Query):return
    comparisons=(exp.EQ,exp.NEQ,exp.GT,exp.GTE,exp.LT,exp.LTE)
    columns=sorted({c for table in public['input'].values() for c in table.get('columns',[])})
    nodes=list(tree.walk())
    # Adjust predicates, relational operators, DISTINCT and column bindings.
    for index,node in enumerate(nodes):
        replacements=[]
        if isinstance(node,comparisons):
            for cls in comparisons:
                if not isinstance(node,cls): replacements.append(cls(this=node.this.copy(),expression=node.expression.copy()))
        elif isinstance(node,(exp.And,exp.Or)):
            replacements.append((exp.Or if isinstance(node,exp.And) else exp.And)(this=node.this.copy(),expression=node.expression.copy()))
        elif isinstance(node,exp.Column):
            replacements=[exp.column(c,table=node.table or None) for c in columns if c!=node.name]
        elif isinstance(node,exp.Literal) and not node.is_string:
            replacements=[exp.Literal.number(v) for v in values if str(v)!=node.this]
        elif isinstance(node,exp.Select):
            item=node.copy(); item.set('distinct',None if node.args.get('distinct') else exp.Distinct()); replacements.append(item)
        for replacement in replacements:
            clone=tree.copy(); found=list(clone.walk())[index]
            if found is clone: clone=replacement.copy()
            else: found.replace(replacement.copy())
            yield clone.sql(dialect='sqlite')+'\n'


def distance(actual, expected):
    """Rank partial public matches without inspecting withheld test cases."""
    if actual==expected:return 0.0
    if type(actual) in (int,float) and type(expected) in (int,float):
        return min(abs(actual-expected),1_000_000)
    if isinstance(actual,list) and isinstance(expected,list):
        return sum(distance(a,b) for a,b in zip(actual,expected))+10*abs(len(actual)-len(expected))
    return 1000.0


def bounded_search(diagnosis,snapshot,contract,excluded):
    """Search one structural edit, then explore a bounded second-edit beam."""
    data=snapshot['data']; public=contract['data']['cases'][0]; kind=contract['data']['kind']
    values=numeric_values(public)
    def edits(source):
        if kind=='config': return config_edits(source,contract['data']['spec'],values)
        if kind=='python': return python_edits(source,values)
        return sql_edits(source,public,values)
    one=dict(contract,data=dict(contract['data'],cases=[public]))
    if test_source(data['current'],one)[0]['passed']:
        return [],0
    attempts=0; found=[]; seen={data['current'],data['previous'],*excluded}; beam=[]
    def inspect(source,collect_partial=False,limit=MAX_ATTEMPTS):
        nonlocal attempts
        for candidate in edits(source):
            if attempts>=limit or len(found)>=MAX_PUBLIC_MATCHES: break
            if candidate in seen or not safe_source(candidate):continue
            seen.add(candidate);attempts+=1
            outcome=test_source(candidate,one)[0]
            if not outcome['passed']:
                if collect_partial and 'actual' in outcome:
                    beam.append((distance(outcome['actual'],public['expected']),candidate))
                continue
            d=diagnosis['diagnosis']
            found.append(dict(id=f'search-{len(found)+1}',action_type='proposed_patch',description='Review a minimal source correction found by bounded repair search.',
                target={**{k:data[k] for k in ('component','repository','path')},'revision':data['current_revision']},
                evidence_ids=list(dict.fromkeys(d['evidence_ids']+[snapshot['id'],contract['id']])),proposed_diff=None,
                rationale='A bounded structural repair satisfies the public acceptance example. Independent checks determine whether it generalizes.',
                preconditions=['Confirm the captured target and revision before any engineer action.'],status='proposed_not_applied',
                snapshot_id=snapshot['id'],contract_id=contract['id'],replacement=candidate,origin='bounded_search'))
    try:
        inspect(data['current'],collect_partial=True,limit=MAX_ATTEMPTS//2)
        if not found and kind in ('python','sql'):
            # Give each of the six best partial public outputs a fair share of
            # the remaining budget. No acceptance-case result beyond case 1 enters this search.
            leaders=sorted(beam,key=lambda item:item[0])[:6]
            for i,(_,candidate) in enumerate(leaders):
                remaining=MAX_ATTEMPTS-attempts
                if remaining<=0 or found:break
                inspect(candidate,limit=attempts+max(1,remaining//(len(leaders)-i)))
    except (ValueError,TypeError,KeyError,AttributeError,SyntaxError,ImportError,ArithmeticError):
        pass
    return found,attempts
