"""The only place that builds database keys.

Every record of a company carries that company's permanent id inside its key
(CO#<id>#...), so one company's query can never reach another's rows. A test
fails if key text such as "BILL#" appears anywhere else in the app.
Only two shapes are not scoped: the sign-in record USER#<sub> (found before the
company is known, and it holds the company id) and the company records themselves.
"""


def company(company_id: str) -> str:
    return f"COMPANY#{company_id}"


def company_code(code: str) -> str:
    """Lock record that keeps two companies from sharing a code."""
    return f"COMPANYCODE#{code}"


def user(sub: str) -> str:
    return f"USER#{sub}"


def _co(company_id: str) -> str:
    if not company_id:
        raise ValueError("company id is required")  # never build an unscoped key by accident
    return f"CO#{company_id}#"


def users_partition(company_id: str) -> str:
    return f"{_co(company_id)}USERS"


def bill(company_id: str, bill_no: str) -> str:
    return f"{_co(company_id)}BILL#{bill_no}"


def call(company_id: str, call_id: str) -> str:
    return f"{_co(company_id)}CALL#{call_id}"


def bill_counter(company_id: str) -> str:
    return f"{_co(company_id)}COUNTER#bill"


def idempotency(company_id: str, sub: str, client_id: str) -> str:
    return f"{_co(company_id)}IDEM#{sub}#{client_id}"


def worker(company_id: str, sub: str) -> str:
    return f"{_co(company_id)}WORKER#{sub}"


def day(company_id: str, day_iso: str) -> str:
    return f"{_co(company_id)}DAY#{day_iso}"


def phone(company_id: str, number: str) -> str:
    return f"{_co(company_id)}PHONE#{number}"
