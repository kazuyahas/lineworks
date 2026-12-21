"""Run from project root to remove the old holidaywork placeholder route."""
from pathlib import Path
import ast
import shutil

path = next((p for p in (Path('src/app/routers/apply.py'), Path('app/routers/apply.py')) if p.is_file()), None)
if path is None:
    raise SystemExit('app/routers/apply.py が見つかりません。Gitリポジトリのルートで実行してください。')
source = path.read_text(encoding='utf-8')
tree = ast.parse(source)
target = None
for node in tree.body:
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        continue
    for decorator in node.decorator_list:
        if isinstance(decorator, ast.Call) and decorator.args and isinstance(decorator.args[0], ast.Constant):
            if decorator.args[0].value == '/apply/holidaywork':
                target = node
                break
    if target:
        break
if target is None:
    print('旧 /apply/holidaywork ルートはありません。変更不要です。')
else:
    lines = source.splitlines(keepends=True)
    start = min([target.lineno] + [d.lineno for d in target.decorator_list]) - 1
    end = target.end_lineno
    # Remove the adjacent marker comment as well if present.
    if start > 0 and lines[start-1].strip() == '# /apply/holidaywork':
        start -= 1
    updated = ''.join(lines[:start] + lines[end:])
    compile(updated, str(path), 'exec')
    backup = path.with_name('apply.py.before_holidaywork_fix')
    shutil.copy2(path, backup)
    path.write_text(updated, encoding='utf-8')
    print(f'修正完了: {path}\nバックアップ: {backup}')
print('main.py に holidaywork_workflow.router が登録されていることを確認してください。')
