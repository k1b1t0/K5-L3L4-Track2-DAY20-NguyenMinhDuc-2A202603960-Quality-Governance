from typing import Literal

from lib.contracts import (contract_columns, contract_primary_key, enum, fixture_valid, logical_type,
                           migration_matches, valid_contract, version)
from lib.types import Approval, Change, CiResult, Contract, Migration, Ownership


def classify_changes(base: Contract, proposed: Contract) -> list[Change]:
    """Nhận hợp đồng ODCS base và candidate đã đọc.
    Trả danh sách Change có trường, dạng thay đổi và mức tương thích.
    Đổi tên được biểu diễn bằng hai thay đổi. Xét cả enum, khóa chính và mô tả.
    Đổi status thành order_status từ 1.4.0 lên 1.5.0 tạo 2 thay đổi phá tương thích.
    kind thuộc REMOVE, ADD, TYPE, REQUIRED, ENUM, DESCRIPTION, CLASSIFICATION, PRIMARY_KEY.
    classification là BREAKING hoặc COMPATIBLE theo docs/CONTRACT_RULES.md.
    Phần cột mất và cột thêm đã cấp sẵn. Cần bổ sung cột chung và khóa chính.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    old, new = contract_columns(base), contract_columns(proposed)
    changes = []
    for field in sorted(old.keys() - new.keys()):
        changes.append(Change(field, "REMOVE", "BREAKING", old[field]))
    for field in sorted(new.keys() - old.keys()):
        classification = "BREAKING" if new[field].get("required") else "COMPATIBLE"
        changes.append(Change(field, "ADD", classification, after=new[field]))
    for field in sorted(old.keys() & new.keys()):
        o, n = old[field], new[field]
        ot, nt = logical_type(o), logical_type(n)
        if ot != nt:
            classification = "COMPATIBLE" if (ot == "int" and nt == "bigint") else "BREAKING"
            changes.append(Change(field, "TYPE", classification, ot, nt))
        orq, nrq = bool(o.get("required", False)), bool(n.get("required", False))
        if orq != nrq:
            classification = "BREAKING" if nrq else "COMPATIBLE"
            changes.append(Change(field, "REQUIRED", classification, orq, nrq))
        oe, ne = enum(o), enum(n)
        if oe != ne:
            if ne is None or (oe is not None and set(oe) <= set(ne)):
                classification = "COMPATIBLE"
            else:
                classification = "BREAKING"
            changes.append(Change(field, "ENUM", classification, oe, ne))
        oc, nc = o.get("classification"), n.get("classification")
        if oc != nc:
            changes.append(Change(field, "CLASSIFICATION", "COMPATIBLE", oc, nc))
        od, nd = o.get("description"), n.get("description")
        if od != nd:
            changes.append(Change(field, "DESCRIPTION", "COMPATIBLE", od, nd))
    opk, npk = contract_primary_key(base), contract_primary_key(proposed)
    if opk != npk:
        changes.append(Change("primaryKey", "PRIMARY_KEY", "BREAKING", opk, npk))
    return changes


def required_bump(changes: list[Change]) -> Literal["major", "minor", "patch"]:
    """Nhận danh sách Change từ phép so hợp đồng.
    Trả major, minor hoặc patch tối thiểu theo thay đổi nghiêm trọng nhất.
    Danh sách rỗng có mức tối thiểu patch.
    Thêm 1 cột optional và sửa 1 mô tả yêu cầu minor, ví dụ 1.4.0 lên 1.5.0.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if any(c.classification == "BREAKING" for c in changes):
        return "major"
    if any(c.kind in ("ADD", "TYPE", "REQUIRED", "ENUM", "CLASSIFICATION") for c in changes):
        return "minor"
    return "patch"


def contract_gate(base: Contract, proposed: Contract, migration: Migration | None,
                  trusted_approvals: list[Approval], ownership: Ownership,
                  rows: list[dict[str, object]]) -> CiResult:
    """Nhận base, candidate, migration tùy chọn, registry phê duyệt tin cậy, ownership và các hàng fixture.
    Trả CiResult(decision, reason, fixture_check, changes). decision là PASS hoặc BLOCK.
    reason theo bảng "Thứ tự quyết định" trong docs/CONTRACT_RULES.md. Hai reason khi PASS là
    COMPATIBLE_CHANGE (không tăng major) và MIGRATION_VERIFIED (tăng major).
    fixture_check là SKIPPED khi chưa chạy fixture, PASS hoặc FAIL khi đã chạy.
    version(contract) trả bộ số (major, minor, patch). migration_matches và fixture_valid
    được cấp sẵn trong lib/contracts.py.
    Kiểm hình dạng và phiên bản trước khi kiểm phê duyệt, migration và fixture. Fixture rỗng không xác nhận migration.
    Đổi cột ở 1.5.0 bị BLOCK. Candidate 2.0.0 cần đủ phê duyệt khớp digest và fixture đạt.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if (not valid_contract(base) or not valid_contract(proposed)
            or base.document["id"] != proposed.document["id"]):
        return CiResult("BLOCK", "INVALID_CONTRACT")
    changes = classify_changes(base, proposed)
    bump = required_bump(changes)
    base_ver = version(base)
    prop_ver = version(proposed)
    major_bumped = prop_ver[0] > base_ver[0]
    if bump == "major" and not major_bumped:
        return CiResult("BLOCK", "BREAKING_REQUIRES_MAJOR", "SKIPPED", changes)
    if prop_ver <= base_ver or (bump == "minor" and prop_ver[:2] <= base_ver[:2]):
        return CiResult("BLOCK", "VERSION_BUMP_TOO_SMALL", "SKIPPED", changes)
    if not major_bumped:
        return CiResult("PASS", "COMPATIBLE_CHANGE", "SKIPPED", changes)
    approved = {
        a.consumer_id
        for a in trusted_approvals
        if a.to_version == proposed.document["version"]
        and a.candidate_sha256 == proposed.sha256
    }
    if not (approved >= ownership.required_consumers):
        return CiResult("BLOCK", "MISSING_CONSUMER_APPROVAL", "SKIPPED", changes)
    if not migration_matches(base, proposed, migration):
        return CiResult("BLOCK", "MIGRATION_MISMATCH", "SKIPPED", changes)
    if not rows or not fixture_valid(proposed, rows, migration):
        return CiResult("BLOCK", "FIXTURE_FAILED", "FAIL", changes)
    return CiResult("PASS", "MIGRATION_VERIFIED", "PASS", changes)
