"""Bounded behavioral checks using separately provided synthetic acceptance inputs.

SQL runs in an ephemeral SQLite database with an authorizer. Python uses a
small expression interpreter (no eval, exec, import or arbitrary calls).
Config checks model documented operations on synthetic numeric sequences.
"""
import ast
import hashlib
import json
import math
import operator
import re
import sqlite3
from contextlib import closing

from agent.evidence import bounded_read, directory, contains_injection, redact, invalid_constant
from .tools import safe_source

FILENAME = 'remediation_validation.json'
LIMIT = 100
IDENT = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{0,50}$')
LIMIT_VALUE = 1_000_000


def scalar(value):
    if value is None or type(value) is bool:
        return value
    if type(value) in (int, float) and math.isfinite(value) and abs(value) <= LIMIT_VALUE:
        return value
    if type(value) is str and len(value) <= 100 and redact(value) == value and not contains_injection(value):
        return value
    raise ValueError('Unsupported synthetic value')


def bounded_values(value, depth=0):
    if depth > 4:
        raise ValueError('Nested synthetic input too deep')
    if isinstance(value, list) and len(value) <= LIMIT:
        return [bounded_values(item, depth+1) for item in value]
    if isinstance(value, dict) and len(value) <= 20:
        if not all(isinstance(key,str) and IDENT.fullmatch(key) and redact('x',key) == 'x' for key in value):
            raise ValueError('Unsafe synthetic field')
        return {key:bounded_values(item, depth+1) for key,item in value.items()}
    return scalar(value)


def read_contracts(bundle, snapshots):
    if bundle is None or not snapshots:
        return [], 'No scoped target available'
    try:
        root = directory(bundle)
        if not (root/FILENAME).exists():
            return [], 'No behavioral contract supplied'
        raw = bounded_read(root,FILENAME)
        if len(raw) > 100_000:
            raise ValueError('Contract too large')
        content = json.loads(raw,parse_constant=invalid_constant)
        if not isinstance(content,list) or len(content)>20:
            raise ValueError('Invalid contract list')
        output=[]
        for index,item in enumerate(content,1):
            if not isinstance(item,dict):
                raise ValueError('Invalid contract')
            matches=[s for s in snapshots if all(item.get(key)==s['data'][key] for key in ('component','batch_id','repository','path','current_revision'))]
            if len(matches)!=1:
                continue
            target=matches[0]; data=target['data']; kind=item.get('kind')
            if kind != {'json':'config','python':'python','sql':'sql'}[data['language']]:
                raise ValueError('Incompatible contract')
            cases=item.get('cases')
            if not isinstance(cases,list) or not 2<=len(cases)<=12:
                raise ValueError('Need at least two bounded acceptance cases')
            projected=[]
            for case in cases:
                if set(case)!= {'input','expected'}:
                    raise ValueError('Invalid acceptance case')
                inputs=bounded_values(case['input'])
                if kind=='sql': validate_tables(inputs)
                projected.append({'input':inputs,'expected':bounded_values(case['expected'])})
            spec=bounded_values(item.get('spec',{}))
            output.append({'id':f'E-validation-{index:03d}','source':FILENAME,'record':index,'sha256':hashlib.sha256(raw).hexdigest(),
                           'data':{'target_id':target['id'],'kind':kind,'spec':spec,'cases':projected}})
        if len({row['data']['target_id'] for row in output}) != len(output):
            raise ValueError('Ambiguous test contract for target')
        return output, 'Scoped synthetic acceptance contract retrieved' if output else 'No contract matched an exact target'
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError,OverflowError):
        return [], 'Behavioral contract invalid or unsafe'


BINARY = {ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv,
          ast.FloorDiv:operator.floordiv,ast.Mod:operator.mod}
COMPARE = {ast.Eq:operator.eq,ast.NotEq:operator.ne,ast.Lt:operator.lt,ast.LtE:operator.le,ast.Gt:operator.gt,ast.GtE:operator.ge}


def expression(node, env):
    if isinstance(node,ast.Constant): return scalar(node.value)
    if isinstance(node,ast.Name) and node.id in env: return env[node.id]
    if isinstance(node,ast.Subscript):
        base=expression(node.value,env); key=expression(node.slice,env)
        if type(base) is not dict or type(key) is not str: raise ValueError('Unsupported lookup')
        return base[key]
    if isinstance(node,ast.BinOp) and type(node.op) in BINARY:
        a,b=expression(node.left,env),expression(node.right,env)
        if type(a) not in (int,float) or type(b) not in (int,float): raise ValueError('Numeric operands required')
        return scalar(BINARY[type(node.op)](a,b))
    if isinstance(node,ast.UnaryOp) and type(node.op) in (ast.USub,ast.UAdd,ast.Not):
        value=expression(node.operand,env)
        return scalar({ast.USub:operator.neg,ast.UAdd:operator.pos,ast.Not:operator.not_}[type(node.op)](value))
    if isinstance(node,ast.Compare) and len(node.ops)==1 and type(node.ops[0]) in COMPARE:
        return COMPARE[type(node.ops[0])](expression(node.left,env),expression(node.comparators[0],env))
    if isinstance(node,ast.IfExp):
        return expression(node.body if expression(node.test,env) else node.orelse,env)
    if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in ('abs','min','max','round','int') and not node.keywords:
        args=[expression(a,env) for a in node.args]
        if not args or len(args)>3 or any(type(a) not in (int,float) for a in args): raise ValueError('Unsupported call arguments')
        if node.func.id=='round' and len(args)>1 and (type(args[1]) is not int or abs(args[1])>6): raise ValueError('Invalid precision')
        return scalar({'abs':abs,'min':min,'max':max,'round':round,'int':int}[node.func.id](*args))
    raise ValueError('Unsupported Python expression')


def python_run(source, inputs):
    module=ast.parse(source)
    if len(list(ast.walk(module)))>100 or len(module.body)!=1:
        raise ValueError('Only a bounded single function is supported')
    fn=module.body[0]
    if (not isinstance(fn,ast.FunctionDef) or fn.name!='transform' or fn.decorator_list or len(fn.args.args)!=1 or
            fn.args.vararg or fn.args.kwarg or fn.args.defaults or fn.args.kwonlyargs or fn.args.posonlyargs or fn.returns or
            fn.args.args[0].annotation or len(fn.body)!=1 or not isinstance(fn.body[0],ast.Return)):
        raise ValueError('Expected a pure transform(row) with one return expression')
    # Reject dangerous syntax even in a branch which tests never exercise.
    allowed=(ast.Module,ast.FunctionDef,ast.arguments,ast.arg,ast.Return,ast.Constant,ast.Name,ast.Load,ast.Subscript,
             ast.BinOp,ast.UnaryOp,ast.Compare,ast.IfExp,ast.Call,*BINARY,*COMPARE,ast.USub,ast.UAdd,ast.Not)
    if any(not isinstance(node,allowed) for node in ast.walk(module)):
        raise ValueError('Unsupported Python syntax')
    arg=fn.args.args[0].arg
    for node in ast.walk(fn.body[0]):
        if isinstance(node,ast.Name) and node.id not in {arg,'abs','min','max','round','int'}: raise ValueError('Unknown name')
        if isinstance(node,ast.Call) and (not isinstance(node.func,ast.Name) or node.func.id not in {'abs','min','max','round','int'}): raise ValueError('Unknown function')
    if not isinstance(inputs,list) or any(type(row) is not dict for row in inputs): raise ValueError('Expected synthetic rows')
    return [scalar(expression(fn.body[0].value,{arg:row})) for row in inputs]


def validate_tables(tables):
    if not isinstance(tables,dict) or not tables or len(tables)>4:
        raise ValueError('Invalid synthetic tables')
    for name,table in tables.items():
        if not IDENT.fullmatch(name) or redact('x',name)!='x' or not isinstance(table,dict) or set(table)!= {'columns','rows'}:
            raise ValueError('Invalid table')
        columns,rows=table['columns'],table['rows']
        if not isinstance(columns,list) or not columns or len(columns)>12 or len(set(columns))!=len(columns) or any(not isinstance(c,str) or not IDENT.fullmatch(c) or redact('x',c)!='x' for c in columns):
            raise ValueError('Invalid or sensitive columns')
        if not isinstance(rows,list) or len(rows)>LIMIT or any(not isinstance(row,list) or len(row)!=len(columns) for row in rows):
            raise ValueError('Invalid rows')
        for row in rows:
            for value in row: scalar(value)


def sql_run(source, tables):
    # All setup uses controlled SQL and parameterized values on a private database.
    import sqlglot
    from sqlglot import exp
    try:
        statements=sqlglot.parse(source,read='sqlite')
    except sqlglot.errors.SqlglotError as exc:
        raise ValueError('Unsupported SQL syntax') from exc
    if len(statements)!=1 or not isinstance(statements[0],exp.Query) or len(list(statements[0].walk()))>120:
        raise ValueError('Expected one bounded read-only query')
    validate_tables(tables)
    with closing(sqlite3.connect(':memory:')) as db:
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,100_000)
        db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH,6000)
        db.setlimit(sqlite3.SQLITE_LIMIT_COLUMN,50)
        for name, table in tables.items():
            columns,rows=table['columns'],table['rows']
            db.execute(f'CREATE TABLE "{name}" ('+','.join('"'+c+'"' for c in columns)+')')
            db.executemany(f'INSERT INTO "{name}" VALUES ('+','.join('?' for _ in columns)+')',[[scalar(x) for x in row] for row in rows])
        allowed_functions={'count','sum','avg','min','max','round','abs','coalesce','lower','upper','length','total','ifnull'}
        def authorize(action,one,two,db_name,source_name):
            if action==sqlite3.SQLITE_SELECT or (action==sqlite3.SQLITE_READ and one in tables and db_name=='main'):
                return sqlite3.SQLITE_OK
            if action==sqlite3.SQLITE_FUNCTION and two and two.lower() in allowed_functions:
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        db.set_authorizer(authorize)
        cycles=0
        def progress():
            nonlocal cycles
            cycles+=1
            return int(cycles>100)
        db.set_progress_handler(progress,1000)
        result=db.execute(source).fetchmany(LIMIT+1)
        if len(result)>LIMIT: raise ValueError('Output limit exceeded')
        return [[scalar(x) for x in row] for row in result]


def config_run(source, spec, inputs):
    config=json.loads(source,parse_constant=invalid_constant)
    if not isinstance(config,dict) or not isinstance(inputs,list) or any(type(x) not in (int,float) for x in inputs):
        raise ValueError('Expected config and synthetic numeric rows')
    key=spec['field']; value=config[key]; operation=spec['operation']
    if type(value) not in (int,float): raise ValueError('Expected numeric parameter')
    scalar(value)
    if operation=='scale': return [scalar(x*value) for x in inputs]
    if operation=='minimum': return [x for x in inputs if x>=value]
    if operation=='maximum': return [x for x in inputs if x<=value]
    if operation=='limit' and type(value) is int and 0<=value<=LIMIT: return inputs[:value]
    if operation=='offset': return [scalar(x+value) for x in inputs]
    if operation=='equals': return [x for x in inputs if x==value]
    raise ValueError('Unsupported config operation')


def execute(kind, source, spec, inputs):
    if not safe_source(source): raise ValueError('Unsafe source')
    if kind=='python': return python_run(source, inputs)
    if kind=='sql': return sql_run(source,inputs)
    if kind=='config': return config_run(source,spec,inputs)
    raise ValueError('Unknown execution mode')


def test_source(source, contract):
    data=contract['data']; results=[]
    for i,case in enumerate(data['cases']):
        try:
            actual=execute(data['kind'],source,data['spec'],case['input'])
            passed=actual==case['expected']
            row={'case':i+1,'passed':passed,'actual':actual,'expected':case['expected']}
        except (ValueError,TypeError,KeyError,ArithmeticError,sqlite3.Error,ImportError,SyntaxError,AttributeError,RecursionError):
            row={'case':i+1,'passed':False,'error':'Unsupported or failed bounded execution','expected':case['expected']}
        results.append(row)
    return results


def compare(current, replacement, contract):
    baseline=test_source(current,contract); proposed=test_source(replacement,contract)
    before=sum(r['passed'] for r in baseline); after=sum(r['passed'] for r in proposed)
    total=len(baseline)
    reproduced=before<total
    no_regression=all(not b['passed'] or p['passed'] for b,p in zip(baseline,proposed))
    return {'status':'passed' if reproduced and after==total and no_regression else 'failed',
            'engine':contract['data']['kind'],'contract_id':contract['id'],'total':total,'baseline_passed':before,'candidate_passed':after,
            'failure_reproduced':reproduced,'no_regression':no_regression,'baseline':baseline,'candidate':proposed,
            'limitation':'Measured only against supplied synthetic acceptance cases in a bounded isolated interpreter or in-memory SQLite database.'}
