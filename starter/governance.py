import re

from lib.types import (AccessRequest, Classification, Decision, GatewayConnection,
                       PiiSpan, PiiType, Principal)
from lib.vn_codes import PROVINCE_CODES

# Mẫu email cấp sẵn. Mẫu điện thoại và CCCD viết theo bảng trong docs/POLICY.md.
_EMAIL = r"[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+)*@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*\.[A-Za-z]{2,63}"
_PHONE = r"(?:0|\+84)[ .-]?[35789](?:[ .-]?\d){8}"
_NATIONAL_ID = r"\d{12}"

# Câu lệnh cố định của PEP. Tham số duy nhất là vùng lấy từ Decision.
_QUERY = ("SELECT order_id, region, order_status, amount_vnd, masked_email, delivery_note "
          "FROM serving.orders_agent WHERE region = ? ORDER BY order_id")



def detect_pii(value: str | None) -> PiiType | None:
    """Nhận một giá trị chuỗi hoặc None.
    Trả EMAIL, PHONE, NATIONAL_ID khi toàn giá trị khớp, ngược lại trả None.
    Giá trị trống và mã đơn lẫn trong chuỗi được loại. Xét mã tỉnh cho CCCD.
    Số di động có 9 chữ số sau +84 có thể khớp PHONE, còn hotline 1900 6868 thì không.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None
    if re.fullmatch(_EMAIL, s):
        return "EMAIL"
    if re.fullmatch(_PHONE, s):
        return "PHONE"
    if re.fullmatch(_NATIONAL_ID, s) and s[:3] in PROVINCE_CODES:
        return "NATIONAL_ID"
    return None


def _valid_span_bounds(text: str, start: int, end: int, pii_type: PiiType) -> bool:
    if start > 0:
        prev = text[start - 1]
        if prev.isalnum() or prev in "_.":
            return False
        if pii_type == "EMAIL" and prev == "@":
            return False
        if pii_type == "PHONE" and prev in "+-":
            return False
        if pii_type == "NATIONAL_ID" and prev == "-":
            return False
    if end < len(text):
        nxt = text[end]
        if nxt.isalnum() or nxt == "_":
            return False
        if pii_type == "EMAIL" and nxt in "@-":
            return False
        if pii_type in ("PHONE", "NATIONAL_ID") and end + 1 < len(text):
            if nxt in " .-" and text[end + 1].isdigit():
                return False
    return True


def find_pii_spans(text: str) -> list[PiiSpan]:
    """Nhận văn bản tự do, ví dụ ghi chú giao hàng.
    Trả danh sách PiiSpan theo thứ tự vị trí, offset đầu bao gồm và cuối loại trừ.
    Văn bản rỗng cho danh sách rỗng. Bỏ match nằm giữa mã nghiệp vụ và tránh span chồng lấp.
    Chuỗi `Mã 240000` có 0 span. Chuỗi chứa một email độc lập có 1 span.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if not text:
        return []
    candidates: list[PiiSpan] = []
    for m in re.finditer(_EMAIL, text):
        if _valid_span_bounds(text, m.start(), m.end(), "EMAIL"):
            candidates.append(PiiSpan(m.start(), m.end(), "EMAIL"))
    for m in re.finditer(_PHONE, text):
        if _valid_span_bounds(text, m.start(), m.end(), "PHONE"):
            candidates.append(PiiSpan(m.start(), m.end(), "PHONE"))
    for m in re.finditer(_NATIONAL_ID, text):
        if m.group()[:3] in PROVINCE_CODES and _valid_span_bounds(
            text, m.start(), m.end(), "NATIONAL_ID"
        ):
            candidates.append(PiiSpan(m.start(), m.end(), "NATIONAL_ID"))

    candidates.sort(key=lambda sp: (sp.start, -sp.end))
    result: list[PiiSpan] = []
    last_end = -1
    for sp in candidates:
        if sp.start >= last_end:
            result.append(sp)
            last_end = sp.end
    return result


def classify_columns(samples: dict[str, list[str | None]],
                     threshold: float = 0.8) -> dict[str, Classification]:
    """Nhận ánh xạ tên cột sang danh sách mẫu và ngưỡng từ 0 đến 1.
    Trả ánh xạ tên cột sang nhãn Classification.
    Bỏ mẫu trống. Cột là restricted khi tỉ lệ giá trị detect_pii nhận ra đạt ngưỡng,
    ngược lại là internal. Khi không có mẫu sử dụng được, mặc định restricted.
    4/5 giá trị khớp ở ngưỡng 0,8 cho nhãn restricted.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    result: dict[str, Classification] = {}
    for col, vals in samples.items():
        usable = [v for v in vals if isinstance(v, str) and v.strip()]
        if not usable:
            result[col] = "restricted"
            continue
        hits = sum(1 for v in usable if detect_pii(v) is not None)
        result[col] = "restricted" if (hits / len(usable)) >= threshold else "internal"
    return result


def decide(principal: Principal | None, request: AccessRequest) -> Decision:
    """Nhận principal từ registry hoặc None và một AccessRequest.
    Trả Decision gồm allow, mã nguyên nhân và vùng tin cậy khi cho phép.
    Thiếu principal, sai danh tính hoặc thiếu vùng bị từ chối. Xét đúng thứ tự lý do.
    Ma trận 8 request fixture có 2 allow và 6 deny, trong đó agent NORTH yêu cầu SOUTH bị từ chối.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if principal is None:
        return Decision(False, "UNKNOWN_PRINCIPAL")
    if principal.role != "agent":
        return Decision(False, "ROLE_DENIED")
    if request.action != "read":
        return Decision(False, "ACTION_DENIED")
    if request.resource != "orders_agent":
        return Decision(False, "RESOURCE_DENIED")
    if not principal.region or request.region != principal.region:
        return Decision(False, "REGION_DENIED")
    return Decision(True, "ALLOW_REGION", region=principal.region)


def read_orders(con: GatewayConnection, decision: Decision) -> list[dict]:
    """Nhận kết nối gateway và Decision từ PDP.
    Trả hàng của view agent dưới dạng danh sách dict.
    Deny hoặc không có vùng trả danh sách rỗng và không thực thi SQL.
    Khi cho phép: con.execute(_QUERY, [vùng]) trả cursor; cursor.description cho tên cột
    và cursor.fetchall() cho các hàng.
    Trong fixture, một allow NORTH trả 1 hàng 240.000 VND, một deny thực hiện 0 truy vấn.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if not decision.allow or not decision.region:
        return []
    cursor = con.execute(_QUERY, [decision.region])
    cols = [d[0] for d in cursor.description]
    return [dict(zip(cols, row)) for row in cursor.fetchall()]
