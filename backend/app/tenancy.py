"""
Keeps each company's rows apart inside one shared database.

Every session is in one of three states, kept in session.info:
  - company_id set: queries on company-owned tables only see that company's rows, and
    new rows are stamped with it. Authenticated routes get this through DBSession.
  - ALL_COMPANIES set: queries see every company. Only the routes that run before a
    company is known use it (login, refresh, password reset, sign-up) and the scheduler.
  - neither: any query on a company-owned table raises, so a forgotten scope fails
    loudly instead of returning another company's data.

A single statement can also opt out with .execution_options(all_companies=True).

On Postgres the company is also handed to the database (app.current_company_id), whose
row-level security policies apply the same rule for app_user even if this filter is
skipped. That setting lasts one transaction, and routes commit and keep going, so it is
set again at the start of every transaction. ALL_COMPANIES means nothing to Postgres:
before sign-in, cross-company lookups go through the functions in services/auth_lookup.py.
"""
from sqlalchemy import event, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import ORMExecuteState, Session, SessionTransaction, with_loader_criteria

from .models.company import CompanyOwned

COMPANY_ID = "company_id"
ALL_COMPANIES = "all_companies"


class CompanyScopeError(RuntimeError):
    """Company-owned data was touched without saying which company it is for."""


def scope_to_company(session: Session, company_id: int) -> Session:
    session.info[COMPANY_ID] = company_id
    # A request may learn its company after its first query (login looks the user up
    # first); the transaction already open needs the company too.
    if session.in_transaction():
        _tell_postgres(session.connection(), company_id)
    return session


def allow_all_companies(session: Session) -> Session:
    session.info[ALL_COMPANIES] = True
    return session


def session_company_id(session: Session) -> int | None:
    return session.info.get(COMPANY_ID)


def _tell_postgres(connection: Connection, company_id: int) -> None:
    if connection.dialect.name == "postgresql":
        connection.execute(text("SELECT set_config('app.current_company_id', :id, true)"), {"id": str(company_id)})


@event.listens_for(Session, "after_begin")
def _set_company_for_transaction(session: Session, transaction: SessionTransaction, connection: Connection) -> None:
    company_id = session.info.get(COMPANY_ID)
    if company_id is not None:
        _tell_postgres(connection, company_id)


def _company_classes(state: ORMExecuteState) -> list[type]:
    return [mapper.class_ for mapper in state.all_mappers if issubclass(mapper.class_, CompanyOwned)]


@event.listens_for(Session, "do_orm_execute")
def _filter_by_company(state: ORMExecuteState) -> None:
    if not (state.is_select or state.is_update or state.is_delete):
        return
    if state.execution_options.get(ALL_COMPANIES):
        return
    company_classes = _company_classes(state)
    if not company_classes:
        return
    company_id = state.session.info.get(COMPANY_ID)
    if company_id is None:
        if state.session.info.get(ALL_COMPANIES):
            return
        raise CompanyScopeError("Query on company data from a session with no company")
    state.statement = state.statement.options(
        *(
            with_loader_criteria(cls, cls.company_id == company_id, include_aliases=True)
            for cls in company_classes
        )
    )


def _check_company(row: CompanyOwned, company_id: int | None) -> None:
    if company_id is None:
        if row.company_id is None:
            raise CompanyScopeError(f"New {type(row).__name__} has no company")
        return
    if row.company_id is None:
        row.company_id = company_id
    elif row.company_id != company_id:
        raise CompanyScopeError(f"{type(row).__name__} belongs to another company")


@event.listens_for(Session, "before_flush")
def _stamp_and_guard_company(session: Session, flush_context, instances) -> None:
    company_id = session.info.get(COMPANY_ID)
    for row in list(session.new) + list(session.dirty):
        if isinstance(row, CompanyOwned):
            _check_company(row, company_id)
