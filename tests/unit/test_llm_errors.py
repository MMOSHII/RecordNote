from app.core.llm_errors import LLMProviderError, LLMQuotaExceededError, normalize_provider_exception


def test_normalize_gemini_quota_error_extracts_retry_delay():
    message = (
        "429 You exceeded your current quota. "
        "Please retry in 11.643558889s. "
        'violations { quota_id: "GenerateRequestsPerMinutePerProjectPerModel-FreeTier" }'
    )

    error = normalize_provider_exception("gemini", "gemini-2.0-flash", RuntimeError(message))

    assert isinstance(error, LLMQuotaExceededError)
    assert error.status_code == 429
    assert error.retry_after_seconds == 12
    assert error.daily_limit_exhausted is False
    assert "Gemini quota exceeded" in error.message


def test_normalize_gemini_daily_quota_error_marks_daily_limit():
    message = (
        "429 quota exceeded for metric: generativelanguage.googleapis.com/generate_content_free_tier_requests "
        'quota_id: "GenerateRequestsPerDayPerProjectPerModel-FreeTier"'
    )

    error = normalize_provider_exception("gemini", "gemini-2.0-flash", RuntimeError(message))

    assert isinstance(error, LLMQuotaExceededError)
    assert error.daily_limit_exhausted is True
    assert "Daily quota appears exhausted" in error.message


def test_normalize_non_quota_error_returns_generic_provider_error():
    error = normalize_provider_exception("gemini", "gemini-2.0-flash", RuntimeError("boom"))

    assert isinstance(error, LLMProviderError)
    assert not isinstance(error, LLMQuotaExceededError)
    assert error.status_code == 502
    assert "Gemini request failed: boom" == error.message
