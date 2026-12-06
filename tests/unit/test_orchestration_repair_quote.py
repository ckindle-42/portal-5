"""Lab-row matching reads nested Splunk fields and flat rows the same way."""


def test_lab_rows_match_the_backends_nested_fields() -> None:
    from portal.modules.orchestration.disciplines.detection_engineering import checkers

    nested = {"_time": 1.0, "raw": "{}", "fields": {"ServiceName": "svc_backup", "count": "70"}}
    assert checkers._row_matches({"ServiceName": "svc_backup"}, nested)
    assert checkers._row_matches({"ServiceName": "svc_backup"}, {"ServiceName": "svc_backup"})
    assert not checkers._row_matches({"ServiceName": "svc_sql"}, nested)
