from evaluation.submission_protection import SubmissionProtection


def test_cooldown_blocks_rapid_second_submission():
    clock = [100.0]
    guard = SubmissionProtection(cooldown_seconds=1.5, now_fn=lambda: clock[0])
    accepted, reason = guard.submit("Plan my week")
    assert accepted and reason == "accepted"
    guard.finish()
    accepted, reason = guard.submit("Plan my month")
    assert not accepted and reason == "cooldown"


def test_inflight_blocks_repeated_submission():
    guard = SubmissionProtection(now_fn=lambda: 100.0)
    guard.start()
    accepted, reason = guard.submit("Another plan")
    assert not accepted and reason == "in_flight"


def test_submission_after_cooldown():
    clock = [100.0]
    guard = SubmissionProtection(cooldown_seconds=1.5, now_fn=lambda: clock[0])
    guard.submit("Plan one")
    guard.finish()
    clock[0] += 1.5
    accepted, reason = guard.submit("Plan two")
    assert accepted


def test_recovery_after_error():
    clock = [200.0]
    guard = SubmissionProtection(now_fn=lambda: clock[0])
    guard.start()
    guard.finish()
    clock[0] += 1.5
    accepted, reason = guard.submit("Retry")
    assert accepted


def test_empty_goal_is_blocked():
    guard = SubmissionProtection(now_fn=lambda: 300.0)
    accepted, reason = guard.submit("   ")
    assert not accepted and reason == "empty_goal"
