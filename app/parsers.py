import re

PAN_STRICT_RE = re.compile(r"(?<![A-Z0-9])[A-Z]{5}[0-9]{4}[A-Z](?![A-Z0-9])")
PAN_TOKEN_RE = re.compile(r"(?<![A-Z0-9])[A-Z0-9]{10}(?![A-Z0-9])")
AADHAAR_RE = re.compile(r"(?<!\d)([2-9]\d{3})\s?(\d{4})\s?(\d{4})(?!\d)")
DOB_RE = re.compile(r"(\d{2})[/\-.](\d{2})[/\-.](\d{4})")
DOB_MARK_RE = re.compile(r"D[O0]B|BIRTH", re.I)
SKIP_DATE_RE = re.compile(r"DOWNLOAD|ISSUE", re.I)
GENDER_RE = re.compile(r"\b(MALE|FEMALE|TRANSGENDER)\b", re.I)
PIN_RE = re.compile(r"(?<!\d)([1-9]\d{5})(?!\d)")

NOISE = {"INCOME", "TAX", "DEPARTMENT", "GOVT", "GOVERNMENT", "INDIA", "OF", "PERMANENT",
         "ACCOUNT", "NUMBER", "SIGNATURE", "CARD", "FATHER", "FATHERS", "NAME", "DATE",
         "BIRTH", "DOB", "YEAR", "MALE", "FEMALE", "UNIQUE", "IDENTIFICATION",
         "AUTHORITY", "AADHAAR", "ADDRESS", "VID", "ENROLMENT", "HELP"}

PAN_ENTITY = {"P": "Individual", "C": "Company", "H": "HUF", "F": "Firm", "A": "AOP",
              "T": "Trust", "B": "BOI", "L": "Local Authority", "J": "Artificial Juridical Person",
              "G": "Government"}

STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat",
    "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh",
    "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Orissa", "Punjab",
    "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
    "Uttaranchal", "West Bengal", "Andaman and Nicobar Islands", "Andaman & Nicobar Islands",
    "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu", "Dadra and Nagar Haveli",
    "Daman and Diu", "Delhi", "NCT of Delhi", "Jammu and Kashmir", "Jammu & Kashmir", "Ladakh",
    "Lakshadweep", "Puducherry", "Pondicherry",
]
_STATE_MAP = {s.lower(): s for s in STATES}
_STATE_ALT = "|".join(re.escape(s).replace(r"\ ", r"\s+") for s in sorted(STATES, key=len, reverse=True))
_STATE_RE = re.compile(r"(?<![A-Za-z])(" + _STATE_ALT + r")\W{0,3}(\d{6})(?!\d)", re.I)

# --- Verhoeff checksum (Aadhaar's last digit) ---
_d = [[0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],
      [4,0,1,2,3,9,5,6,7,8],[5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],
      [8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0]]
_p = [[0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],
      [9,4,5,3,1,2,6,8,7,0],[4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8]]


def verhoeff_valid(num: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _d[c][_p[i % 8][int(ch)]]
    return c == 0


# ---------------------------------------------------------------- shared helpers
def _fmt_dob(m):
    dd, mm, yyyy = m.groups()
    if not (1 <= int(dd) <= 31 and 1 <= int(mm) <= 12 and 1900 <= int(yyyy) <= 2100):
        return None
    return f"{yyyy}-{mm}-{dd}"


def _dob_index(lines):
    """(line_index, 'YYYY-MM-DD'). Prefers a line labelled DOB/Birth; ignores Download/Issue dates."""
    for i, l in enumerate(lines):
        m = DOB_RE.search(l)
        if m and DOB_MARK_RE.search(l) and _fmt_dob(m):
            return i, _fmt_dob(m)
    for i, l in enumerate(lines):
        m = DOB_RE.search(l)
        if m and not SKIP_DATE_RE.search(l) and _fmt_dob(m):
            return i, _fmt_dob(m)
    return -1, None


def _is_name_line(line: str) -> bool:
    line = line.strip()
    if not re.fullmatch(r"[A-Za-z .']{3,}", line):
        return False
    words = {w.strip(".'").upper() for w in line.split()}
    return not (words & NOISE)



# ---------------------------------------------------------------- reading order
def _first_idx(lines, pred):
    return next((i for i, l in enumerate(lines) if pred(l.upper())), None)


def _pan_reversed(lines):
    """True if the lines were read bottom-to-top (card header appears AFTER the labels)."""
    header = _first_idx(lines, lambda u: "INCOME TAX" in u or "GOVT" in u or "PERMANENT ACCOUNT" in u)
    father = _first_idx(lines, lambda u: "FATHER" in u)
    return None if header is None or father is None else header > father


def _aadhaar_reversed(lines):
    header = _first_idx(lines, lambda u: "GOVERNMENT OF INDIA" in u or "UNIQUE IDENTIFICATION" in u)
    anchor = _dob_index(lines)[0]
    anchor = anchor if anchor >= 0 else _first_idx(lines, lambda u: u.strip().startswith("ADDRESS"))
    return None if header is None or anchor is None else header > anchor


def normalise_order(doc_type, lines):
    """Put lines in natural top-to-bottom order (safe to call twice)."""
    rev = _pan_reversed(lines) if doc_type == "pan" else _aadhaar_reversed(lines)
    return lines[::-1] if rev else lines

# ---------------------------------------------------------------- PAN
_TO_LETTER = {"0": "O", "1": "I", "5": "S", "8": "B", "2": "Z"}
_TO_DIGIT = {"O": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2", "G": "6"}


def _fix_pan(tok: str):
    """Repair OCR confusions (0/O, 1/I, 5/S, 8/B...) for the pattern AAAAA9999A."""
    out = []
    for i, ch in enumerate(tok):
        out.append(_TO_LETTER.get(ch, ch) if (i < 5 or i == 9) else _TO_DIGIT.get(ch, ch))
    s = "".join(out)
    return s if re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", s) else None


def _find_pan(lines):
    text = "\n".join(lines).upper()
    cands = PAN_STRICT_RE.findall(text)                      # exact matches first
    cands += [f for f in (_fix_pan(t) for t in PAN_TOKEN_RE.findall(text)) if f]  # then repaired ones
    for c in cands:
        if c[3] in PAN_ENTITY:                               # 4th letter must be a real holder type
            return c
    return cands[0] if cands else None


def parse_pan(lines):
    lines = normalise_order("pan", lines)
    pan = _find_pan(lines)
    _, dob = _dob_index(lines)

    caps = [(i, l.strip()) for i, l in enumerate(lines) if _is_name_line(l) and l.strip().isupper()]
    father_lbl = next((i for i, l in enumerate(lines) if "FATHER" in l.upper()), None)
    name_lbl = next((i for i, l in enumerate(lines)
                     if re.search(r"\bNAME\b", l.upper()) and "FATHER" not in l.upper()), None)

    name = father = None
    if father_lbl is not None:                               # label-anchored (most reliable)
        father = next((t for i, t in caps if i > father_lbl), None)
        name = next((t for i, t in caps
                     if (name_lbl is None or i > name_lbl) and i < father_lbl), None)
    if name is None and father is None:                      # fallback: reading order
        name = caps[0][1] if caps else None
        father = caps[1][1] if len(caps) > 1 else None

    return {
        "pan_number": pan,
        "pan_valid_format": bool(pan),
        "entity_type": PAN_ENTITY.get(pan[3]) if pan else None,
        "name": name,
        "father_name": father,
        "dob": dob,
    }


_PAN_KEYS = ("INCOME TAX", "PERMANENT ACCOUNT", "GOVT", "FATHER", "DATE OF BIRTH", "SIGNATURE", "DEPARTMENT")


def score_pan(lines) -> int:
    text = " ".join(lines).upper()
    s = sum(k in text for k in _PAN_KEYS)
    s += 3 if _find_pan(lines) else 0
    s += 1 if _dob_index(lines)[0] >= 0 else 0
    s += 2 if _pan_reversed(lines) is False else 0
    return s


# ---------------------------------------------------------------- Aadhaar
def _find_aadhaar_number(lines):
    text = "\n".join(l for l in lines if "VID" not in l.upper())   # VID (16 digits) is not the Aadhaar number
    first = None
    for m in AADHAAR_RE.finditer(text):
        cand = "".join(m.groups())
        if verhoeff_valid(cand):
            return cand, True
        first = first or cand
    return first, False


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip(" ,.-–:")


def _canon_state(raw: str) -> str:
    return _STATE_MAP.get(re.sub(r"\s+", " ", raw).strip().lower(), raw)


def _split_care_of(pre: str):
    cm = re.match(r"\s*([SDWCH])\s*/\s*O\s*[:\-]?\s*([^,]+?)\s*(?:,\s*(.*))?$", pre, re.I | re.S)
    if cm:
        return {"relation": f"{cm.group(1).upper()}/O", "name": _clean(cm.group(2))}, cm.group(3) or ""
    return None, pre


def _address(care_of, line, city, po, sub_district, district, state, pincode, labelled=False):
    pieces = []
    if care_of:
        pieces.append(f"{care_of['relation']}: {care_of['name']}")
    pieces += [x for x in (line, city) if x]
    if po:
        pieces.append(f"PO: {po}")
    if sub_district:
        pieces.append(f"Sub District: {sub_district}")
    if district:
        pieces.append(f"DIST: {district}" if labelled else district)
    if state:
        pieces.append(state)
    return {"care_of": care_of, "line": line, "city": city, "post_office": po,
            "sub_district": sub_district, "district": district, "state": state, "pincode": pincode,
            "formatted": ", ".join(pieces) + f" - {pincode}"}


_LABEL_START_RE = re.compile(r"^\s*(VTC|PO|Sub\s*District|District|Dist)\b\s*[:\-]?", re.I)
_FIELD_STOP = r"(?=,|\s+(?:VTC|PO|Sub\s*District|District|Dist|State|PIN)\b|\s*$)"


def _parse_labelled_address(lines, name=None):
    """UIDAI letters print the address as labelled fields: 'VTC: x, PO: y, District: z, State: s,
    PIN Code: 123456' (larger print than the card, so OCR reads it cleanly)."""
    start = next((i for i, l in enumerate(lines) if _LABEL_START_RE.match(l)), None)
    if start is None:
        return None
    end = next((i for i in range(start, min(start + 9, len(lines)))
                if re.search(r"PIN\s*Code", lines[i], re.I)), None)
    if end is None:
        return None
    text = " ".join(lines[start:end + 1])

    pm = re.search(r"PIN\s*Code\s*[:\-]?\s*(\d{6})(?!\d)", text, re.I)
    sm = re.search(r"State\s*[:\-]?\s*(" + _STATE_ALT + r")", text, re.I)
    if not pm or not sm:
        return None

    def field(label, src):
        m = re.search(r"(?<![A-Za-z])" + label + r"\s*[:\-]?\s*([^,]+?)" + _FIELD_STOP, src, re.I)
        return _clean(m.group(1)) if m else None

    sub_district = field(r"Sub\s*District", text)
    no_sub = re.sub(r"Sub\s*District\s*[:\-]?\s*[^,]+,?", " ", text, flags=re.I)
    vtc, po, district = field("VTC", text), field("PO", text), field(r"(?:District|Dist)", no_sub)

    # house / street (and c/o) sit between the "To" / name line and the first label
    pre, anchored = [], False
    for j in range(start - 1, max(start - 6, -1), -1):
        l = lines[j].strip()
        if re.match(r"^to\b", l, re.I) or (name and _clean(l).lower() == name.lower()):
            anchored = True
            break
        pre.insert(0, l)
    care_of, line = None, None
    if anchored and pre:
        care_of, rest = _split_care_of(", ".join(pre))
        line = _clean(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", rest)) or None

    return _address(care_of, line, vtc, po, sub_district, district,
                    _canon_state(sm.group(1)), pm.group(1), labelled=True)


def _parse_address(lines):
    """'Address:' block, cut at state + pincode, returned as structured fields."""
    idx = next((i for i, l in enumerate(lines) if re.match(r"\s*address\s*[:\-]?", l, re.I)), None)
    if idx is not None:
        first = re.sub(r"^\s*address\s*[:\-]?\s*", "", lines[idx], flags=re.I)
        block = " ".join([first] + lines[idx + 1:])
    else:
        block = " ".join(lines)
        co = re.search(r"(?<![A-Za-z])[SDWCH]\s*/\s*O\s*[:\-]", block, re.I)   # e-Aadhaar letters have no label
        if co:
            block = block[co.start():]

    state = None
    m = _STATE_RE.search(block)
    if m:
        state = _canon_state(m.group(1))
        pincode, pre = m.group(2), block[:m.start()]
    else:
        pm = PIN_RE.search(block) if idx is not None else None
        if not pm:
            return None
        pincode, pre = pm.group(1), block[:pm.start()]
        head, sep, tail = pre.rpartition(",")
        if sep and tail.strip(" -–."):
            state, pre = _clean(tail), head

    pre = pre.strip(" ,-–:.")
    if len(pre) > 220:      # we grabbed unrelated page text (two-column scans): keep only state + pincode
        return _address(None, None, None, None, None, None, state, pincode)

    care_of, rest = _split_care_of(pre)
    rest = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", rest)         # "linesGonda" -> "lines Gonda"
    parts, labels = [], {}
    for part in rest.split(","):
        part = _clean(part)
        if not part:
            continue
        lm = re.match(r"(VTC|PO|Sub\s*District|District|Dist|Post\s*Office)\s*[:\-]\s*(.+)", part, re.I)
        if lm:                                                  # "VTC: x, District: y"
            key = re.sub(r"\s+", "", lm.group(1)).lower()
            labels[{"dist": "district", "postoffice": "po"}.get(key, key)] = _clean(lm.group(2))
        else:
            parts.append(part)

    line = city = district = None
    po, sub_district = labels.get("po"), labels.get("subdistrict")
    if "district" in labels or "vtc" in labels:
        district, city = labels.get("district"), labels.get("vtc")
        line = ", ".join(parts) or None
    elif len(parts) == 1:
        line = parts[0]
    elif parts:
        district, body = parts[-1], parts[:-1]
        if body and body[-1].lower() == district.lower():       # "..., Gonda, Gonda, State": VTC == district
            city = body.pop()
        line = ", ".join(body) or None
        if line and city is None and line.lower().endswith(" " + district.lower()):
            line, city = _clean(line[:-len(district)]), district  # OCR glued the city onto the street

    return _address(care_of, line, city, po, sub_district, district, state, pincode,
                    labelled=bool(labels))


def parse_aadhaar(lines):
    lines = normalise_order("aadhaar", lines)
    number, checksum_ok = _find_aadhaar_number(lines)
    dob_idx, dob = _dob_index(lines)

    name = None
    if dob_idx > 0:
        for j in range(dob_idx - 1, -1, -1):
            if _is_name_line(lines[j]):
                name = lines[j].strip().title()
                break

    g = GENDER_RE.search("\n".join(lines))
    address = _parse_labelled_address(lines, name) or _parse_address(lines)
    side = _side(dob, address)

    return {
        "side": side,
        "aadhaar_number": number,
        "aadhaar_masked": f"XXXX XXXX {number[-4:]}" if number else None,
        "aadhaar_checksum_valid": checksum_ok,
        "name": name,
        "dob": dob,
        "gender": g.group(1).capitalize() if g else None,
        "address": address,
    }


def _side(dob, address):
    if dob and address:
        return "both"
    return "front" if dob else ("back" if address else "unknown")


def merge_aadhaar(results):
    """Combine per-page Aadhaar results (e.g. front on page 1, back on page 2)."""
    out = {"side": "unknown", "aadhaar_number": None, "aadhaar_masked": None,
           "aadhaar_checksum_valid": False, "name": None, "dob": None, "gender": None, "address": None}
    num = next((r for r in sorted(results, key=lambda r: not r["aadhaar_checksum_valid"])
                if r["aadhaar_number"]), None)       # checksum-valid numbers win
    if num:
        out.update(aadhaar_number=num["aadhaar_number"], aadhaar_masked=num["aadhaar_masked"],
                   aadhaar_checksum_valid=num["aadhaar_checksum_valid"])
    for r in results:
        for k in ("name", "dob", "gender", "address"):
            if out[k] is None and r.get(k):
                out[k] = r[k]
    out["side"] = _side(out["dob"], out["address"])
    return out


def merge_pan(results):
    ordered = sorted(results, key=lambda r: r["pan_number"] is None)
    out = {k: None for k in ("pan_number", "entity_type", "name", "father_name", "dob")}
    for r in ordered:
        for k in out:
            if out[k] is None and r.get(k):
                out[k] = r[k]
    return {"pan_number": out["pan_number"], "pan_valid_format": bool(out["pan_number"]),
            "entity_type": out["entity_type"], "name": out["name"],
            "father_name": out["father_name"], "dob": out["dob"]}


_AADHAAR_KEYS = ("GOVERNMENT OF INDIA", "UNIQUE IDENTIFICATION", "ADDRESS", "AADHAAR", "UIDAI", "VID", "DOB")


def score_aadhaar(lines) -> int:
    text = " ".join(lines).upper()
    s = sum(k in text for k in _AADHAAR_KEYS)
    s += 1 if GENDER_RE.search(text) else 0
    s += 3 if _find_aadhaar_number(lines)[1] else 0
    s += 1 if _dob_index(lines)[0] >= 0 else 0
    s += 2 if _aadhaar_reversed(lines) is False else 0
    return s