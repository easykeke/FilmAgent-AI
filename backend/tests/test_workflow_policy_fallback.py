from app.workflow_jobs import _is_provider_policy_block


def test_provider_content_policy_block_is_recognized():
    assert _is_provider_policy_block(RuntimeError('HTTP 422: input new_sensitive (1026)'))
    assert _is_provider_policy_block(RuntimeError('safety_guardrail_blocked'))


def test_non_policy_model_error_does_not_use_template_fallback():
    assert not _is_provider_policy_block(RuntimeError('HTTP 503: upstream unavailable'))