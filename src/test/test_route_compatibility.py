"""FastAPI route compatibility guard. Run: pytest -q test_route_compatibility.py

Checks registered routes without HTTP calls or database access.
Set PYTHONPATH=src and run from repository root.
"""
import os
from collections import Counter
from pathlib import Path

from fastapi.routing import APIRoute

# Required for importing the app; no real secrets are needed for route introspection.
os.environ.setdefault('SESSION_SECRET', 'route-test-only-not-for-production')

# main.py mounts app/static relative to the working directory.
ROOT = Path(__file__).resolve().parent
if (ROOT / 'src' / 'app' / 'static').is_dir():
    os.chdir(ROOT / 'src')

from app.main import app  # noqa: E402

# Baseline from src.zip; intentionally only route definitions verified in source.
# Add new routes to this set intentionally as part of feature development.
EXPECTED = {
    ('GET', '/health'),
    ('GET', '/apply'), ('GET', '/apply/my'), ('GET', '/apply/approvals'),
    ('POST', '/apply/approvals/{kind}/{request_id}/decision'),
    ('POST', '/apply/approvals/{kind}/{request_id}/undo'),
    ('GET', '/apply/leave'), ('POST', '/apply/leave/submit'),
    ('GET', '/apply/leave/complete/{request_id}'), ('GET', '/apply/leave/edit'),
    ('GET', '/apply/leave/{request_id}/edit'), ('POST', '/apply/leave/{request_id}/edit'),
    ('POST', '/apply/leave/{request_id}/withdraw'),
    ('POST', '/apply/address/submit'), ('GET', '/apply/address/edit'),
    ('GET', '/apply/address/{request_id}/edit'), ('POST', '/apply/address/{request_id}/edit'),
    ('POST', '/apply/address/{request_id}/withdraw'),
    ('GET', '/apply/name-change'), ('POST', '/apply/name-change/submit'),
    ('GET', '/apply/name-change/complete'),
    ('GET', '/apply/name-change/{request_id}/edit'),
    ('POST', '/apply/name-change/{request_id}/edit'),
    ('POST', '/apply/name-change/{request_id}/withdraw'),
    ('GET', '/apply/commute'), ('POST', '/apply/commute/submit'),
    ('GET', '/apply/commute/complete'), ('GET', '/apply/commute/{rid}/complete'),
    ('GET', '/apply/commute/{rid}/edit'), ('POST', '/apply/commute/{rid}/edit'),
    ('POST', '/apply/commute/{rid}/withdraw'),
    ('GET', '/apply/commute/approvals'), ('GET', '/apply/commute/mine'),
    ('POST', '/apply/commute/{rid}/decision'),
    ('GET', '/apply/bank/new'), ('POST', '/apply/bank/submit'),
    ('GET', '/apply/bank/complete'),
    ('GET', '/apply/bank/{request_id}/edit'), ('POST', '/apply/bank/{request_id}/edit'),
    ('POST', '/apply/bank/{request_id}/withdraw'),
    ('GET', '/apply/late-early/new'), ('POST', '/apply/late-early/submit'),
    ('GET', '/apply/late-early/complete'),
    ('GET', '/apply/late-early/{request_id}/edit'),
    ('POST', '/apply/late-early/{request_id}/edit'),
    ('POST', '/apply/late-early/{request_id}/withdraw'),
    ('GET', '/apply/late-early/approvals'),
    ('POST', '/apply/late-early/{request_id}/decision'),
    ('GET', '/apply/holidaywork'), ('POST', '/apply/holidaywork/submit'),
    ('GET', '/apply/holidaywork/complete/{request_id}'),
    ('GET', '/apply/holidaywork/{request_id}/edit'),
    ('POST', '/apply/holidaywork/{request_id}/edit'),
    ('POST', '/apply/holidaywork/{request_id}/withdraw'),
    ('GET', '/apply/overtime'),
    ('POST', '/apply/overtime/submit'),
    ('GET', '/apply/overtime/complete/{request_id}'),
    ('POST', '/apply/overtime/{request_id}/withdraw'),
    ('GET', '/apply/overtime/{request_id}/edit'),
    ('POST', '/apply/overtime/{request_id}/edit'),
    ('GET', '/apply/hr/approved'),
    ('GET', '/apply/hr/approved/{kind}/{request_id}'),
    ('GET', '/auth/login'), ('GET', '/auth/callback'),
    ('POST', '/admin/register_menu'), ('POST', '/admin/start_work_menu'),
    ('GET', '/admin/users'), ('GET', '/api/approvers'),
    ('GET', '/api/default-approver'),
    ('POST', '/apply/admin/default-approver'),
    ('GET', '/apply/admin/approvers'),
    ('POST', '/apply/admin/approvers/{operation}'),
    ('GET', '/api/bank-lookup/banks/{bank_code}'),
    ('GET', '/api/bank-lookup/banks/{bank_code}/branches/{branch_code}'),
}


def registered():
    return [(method, route.path) for route in app.routes
            if isinstance(route, APIRoute)
            for method in route.methods if method not in {'HEAD', 'OPTIONS'}]


def test_existing_routes_preserved():
    missing = EXPECTED - set(registered())
    assert not missing, 'Missing or renamed routes:\n' + '\n'.join(map(str, sorted(missing)))


def test_no_duplicate_method_and_path():
    duplicates = {key: count for key, count in Counter(registered()).items() if count > 1}
    assert not duplicates, f'Duplicate routes: {duplicates}'


def test_known_old_routes_not_registered_twice():
    counts = Counter(registered())
    for path in ['/apply', '/apply/leave', '/apply/holidaywork',
                 '/apply/commute', '/apply/admin/approvers',
                 '/apply/my', '/apply/approvals']:
        assert counts[('GET', path)] == 1, path


def test_static_mount_present():
    assert any(route.path == '/static' for route in app.routes)
