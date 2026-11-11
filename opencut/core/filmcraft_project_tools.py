"""Reviewable FilmCraft test-host operations using its public CLI.

The source project and media are read-only. All host writes target a new copy.
Classification reuses OpenCut's project organizer; no project JSON is rewritten.
"""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

from opencut.core.editing_toolkit import artifact
from opencut.core.project_organizer import _classify_media_type


BIN_NAMES = {'video': 'OpenCut Video', 'audio': 'OpenCut Audio',
             'image': 'OpenCut Images', 'other': 'OpenCut Other'}


def _load(filepath):
    source = Path(filepath).resolve()
    if source.suffix.lower() != '.fcproj' or not source.is_file():
        raise ValueError('Choose a saved FilmCraft .fcproj project')
    if source.stat().st_size > 50_000_000: raise ValueError('Project exceeds the 50 MB preview limit')
    raw = source.read_bytes()
    data = json.loads(raw.decode('utf-8-sig'))
    project=data.get('project') if isinstance(data,dict) else None
    if (not isinstance(project,dict) or not isinstance(project.get('items'),dict)
            or not isinstance(project.get('root'),dict)):
        raise ValueError('Unsupported FilmCraft project structure')
    return source, data, hashlib.sha256(raw).hexdigest()


def _tree(bin_node, parent=None):
    if not isinstance(bin_node,dict) or not isinstance(bin_node.get('id'),int) or not isinstance(bin_node.get('name'),str):
        raise ValueError('Unsupported FilmCraft folder structure')
    yield ('bin', bin_node['id'], parent, bin_node['name'])
    children=bin_node.get('children',[])
    if not isinstance(children,list): raise ValueError('Unsupported FilmCraft folder structure')
    for child in children:
        if not isinstance(child,dict): raise ValueError('Unsupported FilmCraft folder entry')
        if 'Bin' in child: yield from _tree(child['Bin'], bin_node['id'])
        elif 'Item' in child: yield ('item', child['Item'], bin_node['id'], '')


def preview_cleanup(filepath):
    source, data, digest = _load(filepath)
    project = data['project']; tree = list(_tree(project['root']))
    existing = {name: ident for kind, ident, parent, name in tree
                if kind == 'bin' and parent == project['root']['id']}
    parents = {ident: parent for kind, ident, parent, _ in tree if kind == 'item'}
    moves = []
    for key, item in project['items'].items():
        media = item.get('kind', {}).get('Media')
        if not media: continue
        ident = item.get('id', int(key))
        if ident not in parents: continue
        path = media.get('media', {}).get('File', {}).get('path', '')
        kind = _classify_media_type(Path(path or item.get('name', '')).suffix)
        name = BIN_NAMES[kind]
        if parents[ident] == existing.get(name): continue
        moves.append(dict(item=ident, name=item.get('name', ''), type=kind,
                          from_bin=parents[ident], to_bin=name, media_path=path))
    return dict(host='FilmCraft', source_project=str(source), plan_id=digest, moves=moves,
                bins=[dict(name=name, existing_id=existing.get(name)) for name in sorted({m['to_bin'] for m in moves})],
                media_files_moved=False, timeline_changed=False, requires_review=True)


def _cli():
    # Requests cannot supply executables or arbitrary CLI commands.
    path = Path('C:/Program Files/FilmCraft/filmcraft-cli.exe')
    if not path.is_file(): raise RuntimeError('FilmCraft CLI is not installed in its standard Windows location')
    return str(path)


def _run(project, data_dir, command, params):
    result = subprocess.run([_cli(), '--data-dir', str(data_dir), '--project', str(project),
                             '--save', 'exec', command, json.dumps(params, ensure_ascii=False)],
                            capture_output=True, encoding='utf-8', errors='replace', timeout=120)
    if result.returncode: raise RuntimeError((result.stderr or result.stdout)[-1800:])
    return json.loads(result.stdout)


def _snapshot(data):
    # Includes all sequence clips, effects, keyframes, markers and media paths.
    return data['project']['items']


def apply_cleanup(filepath, plan_id, output_dir, on_progress=None, cancelled=None):
    plan = preview_cleanup(filepath)
    if plan_id != plan['plan_id']: raise ValueError('The project changed after preview; generate a new plan')
    source, before, _ = _load(filepath)
    folder = Path(artifact(output_dir, 'filmcraft_cleanup', 'work')).resolve()
    folder.mkdir()
    staging = folder / 'working.fcproj'
    target = folder / 'organized.fcproj'
    receipt = dict(status='running', host='FilmCraft', source_project=str(source),
                   source_sha256=plan_id, plan=plan, operations=[])
    receipt_path = folder / 'cleanup-receipt.json'
    def save(): receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    def check():
        if cancelled and cancelled(): raise RuntimeError('Project organization was cancelled')
    try:
        check(); shutil.copyfile(source, staging); save()
        ids = {}
        for entry in plan['bins']:
            check()
            ids[entry['name']] = entry['existing_id']
            if ids[entry['name']] is None:
                ids[entry['name']] = _run(staging, folder/'host-data', 'file.newBin', {'name': entry['name']})['bin']
        for index, move in enumerate(plan['moves']):
            check()
            _run(staging, folder/'host-data', 'project.moveToBin', {'items': [move['item']], 'bin': ids[move['to_bin']]})
            receipt['operations'].append(move); save()
            if on_progress: on_progress(int((index+1)/max(1,len(plan['moves']))*90), 'Organizing project copy')
        _, after, _ = _load(staging)
        if _snapshot(before) != _snapshot(after): raise RuntimeError('Host changed media or timelines unexpectedly')
        parents = {ident: parent for kind,ident,parent,_ in _tree(after['project']['root']) if kind == 'item'}
        if any(parents.get(m['item']) != ids[m['to_bin']] for m in plan['moves']):
            raise RuntimeError('Folder membership could not be verified')
        if _load(source)[2] != plan_id: raise RuntimeError('Source changed during organization; result was not published')
        check(); staging.rename(target)
        receipt.update(status='complete', output_path=str(target), moved_items=len(plan['moves']),
                       timeline_unchanged=True, media_paths_unchanged=True, source_unchanged=True,
                       verification_status='verified', undo_project=str(source))
        save()
        return dict(receipt, receipt_path=str(receipt_path), requires_host_review=True)
    except Exception as error:
        receipt.update(status='failed', error=str(error)); save()
        staging.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        raise
