"""The status check core: running a module's check functions with timeouts, the summary, the cache, and probe memos."""

import logging
import threading
import time
from datetime import datetime

import pytest

from tm_control.core.checks import Check, CheckGroup, Context, Page, Step, StatusCache, run_group


def context():
    return Context(settings=None, manifest=None, secrets=None)


def test_context_setup_defaults_to_none_and_is_kept():
    assert context().setup is None
    summary = {"gathered": True, "flagged": []}
    assert Context(settings=None, manifest=None, secrets=None, setup=summary).setup is summary


def ok_check(check_id, status="ok"):
    return Check(id=check_id, title=check_id, status=status, detail=f"{check_id} detail")


def counting(fn):
    """fn wrapped so that wrapper.calls counts its calls."""

    def wrapper(*args):
        wrapper.calls += 1
        return fn(*args)

    wrapper.calls = 0
    return wrapper


def test_run_group_collects_each_functions_checks():
    def first(ctx):
        return [ok_check("demo.first")]

    def second(ctx):
        return [ok_check("demo.second", "warn")]

    group = run_group(CheckGroup("demo", "Demo", [first, second]), context())
    assert group.id == "demo" and group.title == "Demo"
    assert [c.id for c in group.checks] == ["demo.first", "demo.second"]
    assert [c.status for c in group.checks] == ["ok", "warn"]


def test_a_check_that_raises_becomes_unknown_without_a_traceback():
    def broken(ctx):
        raise RuntimeError("secret-value")

    group = run_group(CheckGroup("demo", "Demo", [broken]), context())
    [check] = group.checks
    assert check.id == "demo.broken"
    assert check.status == "unknown"
    assert check.detail == "The check failed (RuntimeError)."
    assert "secret-value" not in check.detail


def test_a_check_that_hangs_becomes_unknown_within_the_timeout():
    def hangs(ctx):
        time.sleep(3)
        return [ok_check("demo.hangs")]

    def quick(ctx):
        return [ok_check("demo.quick")]

    started = time.monotonic()
    group = run_group(CheckGroup("demo", "Demo", [hangs, quick]), context(), timeout=0.2)
    assert time.monotonic() - started < 1
    hung, done = group.checks
    assert hung.id == "demo.hangs"
    assert hung.status == "unknown"
    assert hung.detail == "The check didn't finish within 0.2 seconds."
    assert done.id == "demo.quick" and done.status == "ok"


def test_a_check_that_raises_timeout_error_is_a_failure_not_a_timeout():
    def times_out_itself(ctx):
        raise TimeoutError("socket")

    [check] = run_group(CheckGroup("demo", "Demo", [times_out_itself]), context()).checks
    assert check.status == "unknown" and check.detail == "The check failed (TimeoutError)."


def test_a_check_that_returns_something_else_becomes_unknown():
    def not_a_list(ctx):
        return {"status": "ok"}

    [check] = run_group(CheckGroup("demo", "Demo", [not_a_list]), context()).checks
    assert check.status == "unknown" and check.detail == "The check failed (TypeError)."


def test_summary_counts_every_status():
    def oks(ctx):
        return [ok_check("a.one"), ok_check("a.two")]

    def others(ctx):
        return [ok_check("b.warn", "warn"), ok_check("b.error", "error"), ok_check("b.unknown", "unknown")]

    cache = StatusCache([CheckGroup("a", "A", [oks]), CheckGroup("b", "B", [others])], context)
    report = cache.report()
    assert report.summary == {"ok": 2, "todo": 0, "warn": 1, "error": 1, "unknown": 1}
    assert [g.id for g in report.groups] == ["a", "b"]


def test_summary_has_every_key_when_a_status_is_absent():
    report = StatusCache([], context).report()
    assert report.summary == {"ok": 0, "todo": 0, "warn": 0, "error": 0, "unknown": 0}
    assert report.groups == []


def test_generated_at_is_iso_8601_with_an_offset_to_the_second():
    generated = datetime.fromisoformat(StatusCache([], context).report().generated_at)
    assert generated.utcoffset() is not None
    assert generated.microsecond == 0


def test_the_hidden_hook_sets_steps_hidden():
    cache = StatusCache([], context, hidden=lambda: True)
    assert cache.report().steps_hidden is True


def test_no_hidden_hook_leaves_steps_hidden_false():
    assert StatusCache([], context).report().steps_hidden is False


def test_a_hidden_hook_that_raises_reads_as_false_and_is_logged_by_class(caplog):
    def hidden():
        raise RuntimeError("secret-value")

    cache = StatusCache([CheckGroup("demo", "Demo", [lambda ctx: [ok_check("demo.check")]])], context, hidden=hidden)
    with caplog.at_level(logging.WARNING):
        report = cache.report()
    assert report.steps_hidden is False
    assert [c.id for g in report.groups for c in g.checks] == ["demo.check"]
    assert [r.getMessage() for r in caplog.records] == ["the status report's hidden hook failed: RuntimeError"]


def test_the_hidden_hook_is_called_once_per_fresh_report():
    calls = []
    cache = StatusCache([], context, ttl=5.0, hidden=lambda: calls.append(1) or False)
    cache.report()
    cache.report()
    assert len(calls) == 1
    cache.expire()
    cache.report()
    assert len(calls) == 2


def test_cache_reuses_a_fresh_report_and_force_bypasses_it():
    fn = counting(lambda ctx: [ok_check("demo.count")])
    fn.__name__ = "count"
    cache = StatusCache([CheckGroup("demo", "Demo", [fn])], context, ttl=5.0)
    first = cache.report()
    assert cache.report() is first
    assert fn.calls == 1
    cache.report(force=True)
    assert fn.calls == 2


def test_cache_runs_the_checks_again_after_the_ttl():
    fn = counting(lambda ctx: [ok_check("demo.count")])
    fn.__name__ = "count"
    cache = StatusCache([CheckGroup("demo", "Demo", [fn])], context, ttl=0.05)
    cache.report()
    time.sleep(0.1)
    cache.report()
    assert fn.calls == 2


def test_prepare_runs_before_each_fresh_report_and_not_for_a_cached_one():
    order = []

    def check(ctx):
        order.append("check")
        return [ok_check("demo.check")]

    cache = StatusCache([CheckGroup("demo", "Demo", [check])], context, ttl=5.0, prepare=lambda: order.append("prepare"))
    cache.report()
    cache.report()
    assert order == ["prepare", "check"]
    cache.report(force=True)
    assert order == ["prepare", "check", "prepare", "check"]


def test_a_prepare_that_raises_leaves_the_report_whole(caplog):
    def prepare():
        raise RuntimeError("secret-value")

    cache = StatusCache([CheckGroup("demo", "Demo", [lambda ctx: [ok_check("demo.check")]])], context, prepare=prepare)
    with caplog.at_level(logging.WARNING):
        report = cache.report()
    assert [check.id for group in report.groups for check in group.checks] == ["demo.check"]
    assert [r.getMessage() for r in caplog.records] == ["the status report's prepare step failed: RuntimeError"]


def test_probes_memo_is_per_report():
    counter = counting(lambda: "Bus 001 Device 001: ID 1d6b:0002")

    def first(ctx):
        return [ok_check("demo.first", "ok" if ctx.probe("lsusb", counter) else "error")]

    def second(ctx):
        return [ok_check("demo.second", "ok" if ctx.probe("lsusb", counter) else "error")]

    cache = StatusCache([CheckGroup("demo", "Demo", [first]), CheckGroup("other", "Other", [second])], context)
    cache.report()
    assert counter.calls == 1
    cache.report(force=True)
    assert counter.calls == 2


def test_concurrent_probe_callers_wait_for_the_first():
    ctx = context()
    started = threading.Event()

    def slow():
        started.set()
        time.sleep(0.1)
        return None  # a None result is memoized too

    slow = counting(slow)
    results = []
    threads = [threading.Thread(target=lambda: results.append(ctx.probe("lspci", slow))) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert slow.calls == 1
    assert results == [None] * 4
    assert ctx.probes == {"lspci": None}


def test_a_probe_that_raises_raises_the_same_error_for_every_caller():
    ctx = context()
    failing = counting(lambda: (_ for _ in ()).throw(OSError("lsusb missing")))
    with pytest.raises(OSError) as first:
        ctx.probe("lsusb", failing)
    with pytest.raises(OSError) as second:
        ctx.probe("lsusb", failing)
    assert first.value is second.value
    assert failing.calls == 1


def test_groups_run_concurrently_so_a_report_takes_about_one_timeout():
    def hangs(ctx):
        time.sleep(1)
        return []

    def hangs_too(ctx):
        time.sleep(1)
        return []

    groups = [CheckGroup("a", "A", [hangs]), CheckGroup("b", "B", [hangs_too])]
    cache = StatusCache(groups, context, timeout=0.3)
    started = time.monotonic()
    report = cache.report()
    assert time.monotonic() - started < 0.6  # one timeout and room to spare; two in series take at least 0.6 s
    assert [c.status for g in report.groups for c in g.checks] == ["unknown", "unknown"]


def cache(groups, steps=(), page_for=None, **kwargs):
    return StatusCache(groups, context, steps=steps, page_for=page_for, **kwargs)


def group_of(*checks):
    def fn(ctx):
        return list(checks)

    fn.__name__ = "demo_checks"
    return CheckGroup("demo", "Demo", [fn])


def statuses(report):
    return {check.id: check.status for group in report.groups for check in group.checks}


def pages(report):
    return {check.id: check.page for group in report.groups for check in group.checks}


SIX = [Step(check=f"s.{n}", title=str(n)) for n in range(6)] + [Step(check="s.opt", title="opt", optional=True)]


def six(**not_ok):
    """The six required checks and the optional one, each ok unless named: six(s_3="todo")."""
    by_id = {name.replace("_", "."): status for name, status in not_ok.items()}
    return [group_of(*[ok_check(step.check, by_id.get(step.check, "ok")) for step in SIX])]


@pytest.mark.parametrize(
    ("not_ok", "done", "is_open"),
    [
        ({}, False, False),  # all six ok: nothing to show, marked or not
        ({}, True, False),
        ({"s_3": "todo"}, False, True),  # a step to do
        ({"s_3": "todo"}, True, True),  # a step to do again at a finished place: a camera added
        ({"s_3": "unknown"}, False, True),  # the middle of setup: can't be checked, never done
        ({"s_3": "unknown"}, True, False),  # a finished place: a problem, not a step
        ({"s_3": "warn"}, True, False),
        ({"s_3": "error"}, True, False),
        ({"s_3": "error"}, False, True),
        ({"s_opt": "warn"}, False, False),  # an optional step never opens the list
    ],
)
def test_steps_open_follows_the_steps_and_the_done_mark(not_ok, done, is_open):
    report = cache(six(**not_ok), steps=SIX, done=lambda all_ok: done).report()
    assert report.steps_open is is_open


def test_the_done_hook_hears_whether_all_six_are_ok():
    heard = []
    cache(six(), steps=SIX, done=lambda all_ok: heard.append(all_ok) or True).report()
    cache(six(s_3="unknown"), steps=SIX, done=lambda all_ok: heard.append(all_ok) or True).report()
    cache(six(s_opt="warn"), steps=SIX, done=lambda all_ok: heard.append(all_ok) or True).report()
    assert heard == [True, False, True]


def test_a_required_step_with_no_check_is_not_ok():
    groups = [group_of(*[ok_check(step.check) for step in SIX if step.check != "s.3"])]
    heard = []
    report = cache(groups, steps=SIX, done=lambda all_ok: heard.append(all_ok) or False).report()
    assert heard == [False] and report.steps_open is True


def test_no_done_hook_is_the_rule_from_before():
    assert cache(six(s_3="unknown"), steps=SIX).report().steps_open is True
    assert cache(six(), steps=SIX).report().steps_open is False


def test_a_report_with_no_steps_has_no_list_to_open():
    assert cache([group_of(ok_check("a.b", "error"))], done=lambda all_ok: False).report().steps_open is False


def test_a_done_hook_that_raises_reads_as_not_done_and_is_logged_by_class(caplog):
    def done(all_ok):
        raise RuntimeError("secret-value")

    with caplog.at_level(logging.WARNING):
        report = cache(six(s_3="unknown"), steps=SIX, done=done).report()
    assert report.steps_open is True
    assert [r.getMessage() for r in caplog.records] == ["the status report's done hook failed: RuntimeError"]


def test_the_done_hook_is_called_once_per_fresh_report():
    calls = []
    status = cache(six(), steps=SIX, done=lambda all_ok: calls.append(1) or True)
    status.report()
    status.report()
    assert len(calls) == 1
    status.expire()
    status.report()
    assert len(calls) == 2


def test_the_summary_counts_five_statuses():
    report = cache([group_of(ok_check("a.b"))]).report()
    assert list(report.summary) == ["ok", "todo", "warn", "error", "unknown"]


def test_todo_stays_on_a_required_step_and_nowhere_else(caplog):
    steps = [Step(check="a.step", title="A"), Step(check="a.optional", title="B", optional=True)]
    status = cache(
        [group_of(ok_check("a.step", "todo"), ok_check("a.optional", "todo"), ok_check("a.other", "todo"))],
        steps=steps,
    )
    with caplog.at_level(logging.WARNING):
        report = status.report()
        status.report(force=True)
    assert statuses(report) == {"a.step": "todo", "a.optional": "warn", "a.other": "warn"}
    assert report.summary["todo"] == 1 and report.summary["warn"] == 2
    assert report.steps == steps
    # Once per process for each id, and only the id is named.
    messages = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert sorted(messages) == sorted(
        [
            "the status report turned a to-do check that is not a required step into a warning: a.optional",
            "the status report turned a to-do check that is not a required step into a warning: a.other",
        ]
    )


def test_every_check_gets_its_page():
    page = Page(text="Cameras", href="/cameras")
    report = cache([group_of(ok_check("a.b"), ok_check("a.c"))], page_for={"a.b": page}.get).report()
    assert pages(report) == {"a.b": page, "a.c": None}
    assert page.external is False


def test_a_report_with_no_steps_or_pages_says_so():
    report = cache([group_of(ok_check("a.b"))]).report()
    assert report.steps == [] and pages(report) == {"a.b": None}


def test_expire_makes_the_next_report_fresh():
    fn = counting(lambda ctx: [ok_check("demo.count")])
    fn.__name__ = "count"
    status = StatusCache([CheckGroup("demo", "Demo", [fn])], context, ttl=5.0)
    status.report()
    status.report()
    assert fn.calls == 1
    status.expire()
    status.report()
    assert fn.calls == 2
