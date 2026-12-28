"""How many pages an organization parsed and extracted (docs/home-plan.md §2.2)."""

from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from lexer_studio.db import PageCount, new_id

Work = Literal["parse", "extract"]


class PageCounts:
    """One row per finished job, kept when its document is deleted."""

    def __init__(self, session: Session, org_id: str):
        self.session, self.org_id = session, org_id

    def add(self, work: Work, pages: int) -> None:
        """Written in the transaction that finishes the job, so a job counts once. The caller commits."""
        if pages > 0:
            self.session.add(PageCount(id=new_id("pc"), org_id=self.org_id, work=work, pages=pages))

    def this_month(self, zone: ZoneInfo) -> dict[Work, list[tuple[date, int]]]:
        """The pages of each day from the 1st up to today, in the visitor's time zone."""
        today = datetime.now(zone)
        first = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        day = func.date(func.timezone(zone.key, PageCount.created_at))
        rows = self.session.execute(
            select(PageCount.work, day, func.sum(PageCount.pages))
            .where(PageCount.org_id == self.org_id, PageCount.created_at >= first).group_by(PageCount.work, day)
        )
        found = {(work, on): pages for work, on, pages in rows}
        days = [first.date() + timedelta(days=n) for n in range(today.day)]
        return {work: [(on, found.get((work, on), 0)) for on in days] for work in ("parse", "extract")}
