"""Declarative module boundaries, dependencies and read-only verification.

A registry entry describes a contract, not a claim that its service is healthy.
Checks report observed files/import edges separately from integration declarations.
"""
from __future__ import annotations
import ast
import json
import os
import subprocess
from pathlib import Path

DEFAULT = Path(__file__).resolve().parent.parent / 'modules' / 'registry.json'
HARNESS_IMPORTS = ('hermes_constants','hermes_cli','agent','tools','gateway','tui_gateway','run_agent')


def load(path=None):
    value=json.loads(Path(path or os.environ.get('WALTER_MODULE_REGISTRY',DEFAULT)).read_text())
    if value.get('version') != 1: raise ValueError('unsupported registry version')
    entries=value.get('modules',[])
    names=[m['id'] for m in entries]
    if len(set(names)) != len(names):raise ValueError('duplicate module id')
    by_id={m['id']:m for m in entries}
    for module in entries:
        if 'contract' in module:
            from .contracts import validate
            validate(module)
        for dep in module.get('requires',[]):
            if dep not in by_id:raise ValueError('unknown dependency: '+dep)
        for path in module.get('backup_paths',[]):
            if not Path(path).is_absolute() or '..' in Path(path).parts:raise ValueError('unsafe backup path')
    seen=set();visiting=set()
    def visit(name):
        if name in visiting:raise ValueError('module dependency cycle: '+name)
        if name in seen:return
        visiting.add(name)
        for dep in by_id[name].get('requires',[]):visit(dep)
        visiting.remove(name);seen.add(name)
    for name in names:visit(name)
    return value


def boundary_imports(path):
    """Static dependency test. Adapter directories are selected separately in the manifest."""
    p=Path(path);found=[]
    for f in ([p] if p.is_file() else sorted(p.rglob('*.py'))):
        if any(x in f.parts for x in ('venv','.venv','tests','__pycache__')):continue
        try: tree=ast.parse(f.read_text())
        except (OSError,SyntaxError) as e:
            found.append({'path':str(f),'problem':type(e).__name__});continue
        for node in ast.walk(tree):
            imports=([n.name for n in node.names] if isinstance(node,ast.Import) else
                     [node.module or ''] if isinstance(node,ast.ImportFrom) and node.level == 0 else [])
            for name in imports:
                if any(name==prefix or name.startswith(prefix+'.') for prefix in HARNESS_IMPORTS):
                    found.append({'path':str(f),'line':node.lineno,'import':name})
    return found


def inspect_module(module, *, scan=False):
    required=module.get('anchors',[])
    missing=[p for p in required if not Path(p).exists()]
    boundaries=[]
    if scan:
        for p in module.get('core_paths',[]):
            if not Path(p).exists():boundaries.append({'path':p,'problem':'missing core'})
            else:boundaries.extend(boundary_imports(p))
    return {'id':module['id'],'installed':not missing,'missing':missing,
            'boundary_checked':scan and bool(module.get('core_paths')),
            'forbidden_imports':boundaries,'runtime_health':'not_probed',
            'requires':module.get('requires',[]),'external':module.get('external',[]),
            'bindings':module.get('bindings',{}),'limitations':module.get('limitations',[]),
            'contract_version':module.get('contract',{}).get('version'),
            'kind':module.get('contract',{}).get('kind'),
            'qualification':'not_probed'}


def report(*, scan=False, live=False, path=None):
    registry=load(path)
    modules=[inspect_module(m,scan=scan) for m in registry['modules']]
    if live:
        units=sorted({u for m in registry['modules'] for u in m.get('services',[])})
        try:
            result=subprocess.run(['systemctl','is-active',*units],capture_output=True,text=True,timeout=15)
            states=dict(zip(units,result.stdout.split()))
        except (OSError,subprocess.TimeoutExpired):states={}
        for m,declared in zip(modules,registry['modules']):
            m['services']={u:states.get(u,'unknown') for u in declared.get('services',[])}
            m['runtime_health']=('active' if all(x=='active' for x in m['services'].values()) else 'degraded') if m['services'] else 'no_dedicated_service'
    out={'schema_version':1,'ok':all(m['installed'] and not m['forbidden_imports'] and m['runtime_health']!='degraded' for m in modules),
         'scope':'installation/source boundaries and optional systemd state; functional health and end-to-end validation remain separate',
         'modules':modules}
    if scan:
        from .interconnect import scan as interconnect
        from .neutrality import scan as neutrality
        out['interconnect']=interconnect()
        out['neutrality']=neutrality()
        from .documentation import scan as documentation
        out['documentation']=documentation(enforce=True)   # blocking since 2026-11-09 (stock caught up in E1)
        out['presentation']=_presentation_check()   # 2026-11-14: an invalid M0/M1 blocks here, not silently at injection
        from .exposure import scan as exposure
        out['exposure']=exposure()   # 2026-11-27: a world-readable credential file blocks (Python security study S0)
        out['ok']=(out['ok'] and out['interconnect']['ok'] and out['neutrality']['ok'] and out['documentation']['ok']
                   and out['presentation']['ok'] and out['exposure']['ok'])
    return out


def _presentation_check():
    """Every presented module's M0 line and M1 card must pass the injection rules (presentation.summary / manifest):
    an invalid one was rejected at injection without anyone seeing it (Router and ops M0, 11-14/11)."""
    from . import presentation
    problems=[]
    for form in ('m0','full'):
        problems+=[p for p in presentation.notes(form,[]).get('problems') or [] if p not in problems]
    tools=presented_tools_check()
    problems+=[f'presentation names a tool the MCP server does not expose: {t} ({", ".join(m)})'
               for t,m in sorted(tools['missing'].items())]
    out={'ok':not problems,'problems':problems}
    if tools['unpresented']:   # warning only: a new tool should be documented by its module (documentation rule)
        out['warnings']=[f'MCP tool presented by no module: {t}' for t in tools['unpresented']]
    return out


MCP_SOURCES = Path(__file__).resolve().parent.parent   # the walter-core folder that holds server.py and its ports


def mcp_tools(root=None):
    """Names of the tools the walter MCP server registers, read statically (no import, no server start): every
    function decorated with `<x>.tool(...)` in the Python files at the root of walter-core."""
    names=set()
    for f in sorted(Path(root or MCP_SOURCES).glob('*.py')):
        try:
            tree=ast.parse(f.read_text())
        except (OSError,SyntaxError):
            continue
        for node in ast.walk(tree):
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
                for d in node.decorator_list:
                    t=d.func if isinstance(d,ast.Call) else d
                    if isinstance(t,ast.Attribute) and t.attr=='tool':
                        names.add(node.name)
    return names


def presented_tools_check(path=None, root=None):
    """The documentation follows the real tools (13/12/2026): a module's `presentation.tools` may only name tools the
    MCP server exposes; a tool no module presents is reported so its module documents it."""
    exposed=mcp_tools(root)
    owners={}
    for m in (load(path) if path else load())['modules']:
        for t in (m.get('presentation') or {}).get('tools') or []:
            owners.setdefault(t,[]).append(m['id'])
    return {'missing':{t:m for t,m in owners.items() if t not in exposed},
            'unpresented':sorted(exposed-set(owners))}


def backup_paths(path=None):
    return sorted({p for m in load(path)['modules'] for p in m.get('backup_paths',[])})
