from __future__ import annotations

import os
from typing import Literal, Optional

import discord
from discord import app_commands
from dotenv import load_dotenv

from app_config import AppConfig
from db import Database, OrderStatus


def _is_admin(interaction: discord.Interaction, admin_role_ids: set[int]) -> bool:
    if not admin_role_ids:
        return True
    if not isinstance(interaction.user, discord.Member):
        return False
    user_role_ids = {r.id for r in interaction.user.roles}
    return not admin_role_ids.isdisjoint(user_role_ids)


def _truncate(s: str, max_len: int) -> str:
    s = s.strip()
    if len(s) <= max_len:
        return s
    return s[: max(0, max_len - 1)].rstrip() + "…"


def _order_embed(order_id: int, order, *, title_prefix: str = "Order") -> discord.Embed:
    e = discord.Embed(title=f"{title_prefix} #{order_id}", color=0x5865F2)
    e.add_field(name="Status", value=order.status, inline=True)
    e.add_field(name="Created", value=order.created_at, inline=True)
    if order.group_link:
        e.add_field(name="Group link", value=_truncate(order.group_link, 1000), inline=False)
    if order.notes:
        e.add_field(name="Notes", value=_truncate(order.notes, 1000), inline=False)
    if order.preview:
        lines: list[str] = []
        if "items" in order.preview and isinstance(order.preview["items"], list):
            for it in order.preview["items"][:20]:
                if isinstance(it, dict):
                    name = str(it.get("name", "")).strip() or "Item"
                    qty = it.get("qty")
                    price = it.get("price")
                    parts = [name]
                    if qty is not None:
                        parts.append(f"x{qty}")
                    if price is not None:
                        parts.append(f"({price})")
                    lines.append(" - " + " ".join(parts))
        if "total" in order.preview:
            lines.append(f"\n**Total:** {order.preview['total']}")
        if lines:
            e.add_field(name="Preview", value=_truncate("\n".join(lines), 1000), inline=False)
    return e


class OrderGroup(app_commands.Group):
    def __init__(self, db: Database, config: AppConfig):
        super().__init__(name="order", description="Create and track order jobs")
        self.db = db
        self.config = config

    @app_commands.command(name="create", description="Create a new order job")
    @app_commands.describe(
        group_link="Optional: group-order link to attach to the job",
        notes="Optional: notes (address notes, customer prefs, etc.)",
    )
    async def create(
        self,
        interaction: discord.Interaction,
        group_link: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> None:
        assert interaction.guild_id is not None
        assert interaction.channel_id is not None
        await interaction.response.defer(ephemeral=True)

        order_id = await self.db.create_order(
            guild_id=interaction.guild_id,
            channel_id=interaction.channel_id,
            created_by_id=interaction.user.id,
            group_link=group_link,
            notes=notes,
        )
        order = await self.db.get_order(order_id)
        await interaction.followup.send(
            embed=_order_embed(order_id, order, title_prefix="Created order"),
            ephemeral=True,
        )

    @app_commands.command(name="list", description="List recent orders")
    @app_commands.describe(status="Optional filter by status", limit="Max results (default 10)")
    async def list(
        self,
        interaction: discord.Interaction,
        status: Optional[Literal["NEW", "PREVIEWED", "ORDERED", "CANCELLED", "FAILED"]] = None,
        limit: Optional[int] = 10,
    ) -> None:
        assert interaction.guild_id is not None
        limit_val = max(1, min(int(limit or 10), 25))
        await interaction.response.defer(ephemeral=True)
        orders = await self.db.list_orders(
            guild_id=interaction.guild_id, status=status, limit=limit_val
        )
        if not orders:
            await interaction.followup.send("No orders found.", ephemeral=True)
            return

        lines = []
        for o in orders:
            link = f" | {o.group_link}" if o.group_link else ""
            lines.append(f"**#{o.id}** `{o.status}` <#{o.channel_id}>{link}")
        await interaction.followup.send("\n".join(lines), ephemeral=True)

    @app_commands.command(name="show", description="Show an order job")
    @app_commands.describe(order_id="Order id")
    async def show(self, interaction: discord.Interaction, order_id: int) -> None:
        await interaction.response.defer(ephemeral=True)
        order = await self.db.get_order(int(order_id))
        if order is None:
            await interaction.followup.send("Order not found.", ephemeral=True)
            return
        await interaction.followup.send(embed=_order_embed(order.id, order), ephemeral=True)

    @app_commands.command(name="set_status", description="Update an order status (admin)")
    @app_commands.describe(order_id="Order id", status="New status")
    async def set_status(
        self,
        interaction: discord.Interaction,
        order_id: int,
        status: Literal["NEW", "PREVIEWED", "ORDERED", "CANCELLED", "FAILED"],
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        if not _is_admin(interaction, self.config.admin_role_ids):
            await interaction.followup.send("Not allowed.", ephemeral=True)
            return
        order = await self.db.get_order(int(order_id))
        if order is None:
            await interaction.followup.send("Order not found.", ephemeral=True)
            return
        await self.db.set_status(order.id, status)  # type: ignore[arg-type]
        order2 = await self.db.get_order(order.id)
        await interaction.followup.send(
            embed=_order_embed(order2.id, order2, title_prefix="Updated order"),
            ephemeral=True,
        )

    @app_commands.command(
        name="add_receipt", description="Attach a receipt/screenshot to an order"
    )
    @app_commands.describe(order_id="Order id", attachment="Receipt image/PDF", notes="Optional notes")
    async def add_receipt(
        self,
        interaction: discord.Interaction,
        order_id: int,
        attachment: discord.Attachment,
        notes: Optional[str] = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        order = await self.db.get_order(int(order_id))
        if order is None:
            await interaction.followup.send("Order not found.", ephemeral=True)
            return
        await self.db.add_attachment_artifact(
            order_id=order.id,
            created_by_id=interaction.user.id,
            attachment_url=attachment.url,
            filename=attachment.filename,
            notes=notes,
        )
        await interaction.followup.send(
            f"Saved attachment for order **#{order.id}**: `{attachment.filename}`",
            ephemeral=True,
        )

    @app_commands.command(name="add_text", description="Paste text for an order (cart/receipt)")
    @app_commands.describe(order_id="Order id", text="Paste receipt/cart text", notes="Optional notes")
    async def add_text(
        self,
        interaction: discord.Interaction,
        order_id: int,
        text: str,
        notes: Optional[str] = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        order = await self.db.get_order(int(order_id))
        if order is None:
            await interaction.followup.send("Order not found.", ephemeral=True)
            return
        await self.db.add_text_artifact(
            order_id=order.id,
            created_by_id=interaction.user.id,
            text=_truncate(text, 10_000),
            notes=notes,
        )
        await interaction.followup.send(f"Saved text for order **#{order.id}**.", ephemeral=True)


class Bot(discord.Client):
    def __init__(self, db: Database, config: AppConfig):
        intents = discord.Intents.default()
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self.db = db
        self.config = config

    async def setup_hook(self) -> None:
        self.tree.add_command(OrderGroup(self.db, self.config))
        await self.tree.sync()

    async def on_ready(self) -> None:
        assert self.user is not None
        print(f"Logged in as {self.user} (id={self.user.id})")


async def _run() -> None:
    load_dotenv()
    config = AppConfig.from_env()
    db = Database(config.sqlite_path)
    await db.connect()
    bot = Bot(db, config)

    try:
        await bot.start(config.discord_token)
    finally:
        await db.close()


if __name__ == "__main__":
    import asyncio

    if os.name == "nt":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(_run())

