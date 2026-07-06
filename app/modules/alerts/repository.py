from __future__ import annotations

from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AccountAlertState


class AccountAlertStateRepository:
    """Persistence for once-per-occurrence alert dedup signatures."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def load_signatures(self, account_ids: Collection[str]) -> dict[tuple[str, str], str | None]:
        if not account_ids:
            return {}
        result = await self._session.execute(
            select(AccountAlertState).where(AccountAlertState.account_id.in_(account_ids))
        )
        rows = result.scalars().all()
        return {(row.account_id, row.alert_kind): row.signature for row in rows}

    async def upsert(self, account_id: str, alert_kind: str, signature: str | None) -> None:
        existing = await self._session.get(AccountAlertState, (account_id, alert_kind))
        if existing is None:
            self._session.add(
                AccountAlertState(
                    account_id=account_id,
                    alert_kind=alert_kind,
                    signature=signature,
                )
            )
        else:
            existing.signature = signature
        await self._session.commit()

    async def delete(self, account_id: str, alert_kind: str) -> None:
        existing = await self._session.get(AccountAlertState, (account_id, alert_kind))
        if existing is None:
            return
        await self._session.delete(existing)
        await self._session.commit()
