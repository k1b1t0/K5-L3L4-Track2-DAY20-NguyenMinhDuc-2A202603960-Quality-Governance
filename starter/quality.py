from lib.types import BatchAction, RuleResult, RuleSpec


def summarize_rule(
    rule: RuleSpec, eligible_count: int, bad_ids: list[str]
) -> RuleResult:
    """Nhận đặc tả rule, số đơn vị đủ điều kiện và danh sách ID lỗi có thể lặp.
    Trả RuleResult có ID chuẩn hóa, tỷ lệ đạt, outcome, severity và action.
    Mẫu số 0 cho NO_DATA và tỷ lệ None. Báo lỗi nếu số ID lỗi phân biệt vượt mẫu số.
    Q01 có 2/3 đơn vị lỗi, tỷ lệ đạt là 1/3. Q06 có 1/20 đơn vị lỗi vẫn đạt 0,95.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch2 s9–s19 và Ch3 s20–s31.
    """
    unique_bad = sorted(set(bad_ids))
    if len(unique_bad) > eligible_count:
        raise ValueError("error")
    if eligible_count == 0:
        return RuleResult(
            rule_id=rule.rule_id,
            eligible_count=0,
            bad_ids=[],
            pass_rate=None,
            outcome="NO_DATA",
            severity=rule.severity,
            action="WARN" if rule.severity == "WARN" else "HOLD",
        )
    passed = eligible_count - len(unique_bad)
    pass_rate = passed / eligible_count
    if passed * 100 >= rule.threshold * eligible_count:
        return RuleResult(
            rule_id=rule.rule_id,
            eligible_count=eligible_count,
            bad_ids=unique_bad,
            pass_rate=pass_rate,
            outcome="PASS",
            severity=rule.severity,
            action="PASS",
        )
    else:
        return RuleResult(
            rule_id=rule.rule_id,
            eligible_count=eligible_count,
            bad_ids=unique_bad,
            pass_rate=pass_rate,
            outcome="FAIL",
            severity=rule.severity,
            action=rule.action,
        )


def decide_action(results: list[RuleResult]) -> BatchAction:
    """Nhận danh sách RuleResult của cùng lô.
    Trả BatchAction nghiêm trọng nhất theo thứ tự của rule.
    Danh sách rỗng trả PASS.
    Một kết quả WARN và một kết quả QUARANTINE cho action QUARANTINE.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch2 s9–s19 và Ch3 s20–s31.
    """
    if not results:
        return "PASS"
    order = {"PASS": 0, "WARN": 1, "QUARANTINE": 2, "HOLD": 3}
    return max((r.action for r in results), key=lambda a: order[a])
