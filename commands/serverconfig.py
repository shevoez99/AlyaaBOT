import asyncio

import discord
from discord import app_commands
from discord.ext import commands

from tagutils import build_nick, default_name, get_config, set_value

ADMIN = discord.Permissions(administrator=True)

GREEN = discord.Color.from_rgb(87, 242, 135)
RED = discord.Color.from_rgb(237, 66, 69)
BLURPLE = discord.Color.from_rgb(88, 101, 242)
GOLD = discord.Color.from_rgb(254, 231, 92)


def make_embed(title: str, description: str, color: discord.Color, guild: discord.Guild) -> discord.Embed:
    embed = discord.Embed(title=title, description=description, color=color)
    if guild.icon:
        embed.set_footer(text=guild.name, icon_url=guild.icon.url)
    else:
        embed.set_footer(text=guild.name)
    embed.timestamp = discord.utils.utcnow()
    return embed


def error_embed(message: str, guild: discord.Guild) -> discord.Embed:
    return make_embed("❌  Something went wrong", message, RED, guild)


def role_problem(guild: discord.Guild, role: discord.Role) -> str | None:
    """Return a reason if the bot can't hand out this role, else None."""
    if role.is_default():
        return "You can't use the **@everyone** role."
    if role.managed:
        return f"{role.mention} is managed by a bot or integration, so it can't be assigned."
    if role >= guild.me.top_role:
        return (
            f"{role.mention} is higher than (or equal to) my highest role.\n"
            "Move my role **above** it in *Server Settings → Roles* and try again."
        )
    return None


class ServerConfig(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ---------- /serverrole ----------
    serverrole = app_commands.Group(
        name="serverrole",
        description="Autorole given to players when they join",
        guild_only=True,
        default_permissions=ADMIN,
    )

    @serverrole.command(name="set", description="Set the role given to players when they join")
    @app_commands.describe(role="The role new players will receive")
    async def serverrole_set(self, interaction: discord.Interaction, role: discord.Role):
        guild = interaction.guild
        problem = role_problem(guild, role)
        if problem:
            return await interaction.response.send_message(embed=error_embed(problem, guild), ephemeral=True)

        set_value(guild.id, "player_role", role.id)
        embed = make_embed(
            "✅  Player Autorole Updated",
            "New players will automatically receive this role when they join.",
            GREEN,
            guild,
        )
        embed.add_field(name="Role", value=role.mention, inline=True)
        embed.add_field(name="Applies to", value="👤 Players", inline=True)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ---------- /botrole ----------
    botrole = app_commands.Group(
        name="botrole",
        description="Role given to bots when they join",
        guild_only=True,
        default_permissions=ADMIN,
    )

    @botrole.command(name="set", description="Set the role given to bots when they join")
    @app_commands.describe(role="The role new bots will receive")
    async def botrole_set(self, interaction: discord.Interaction, role: discord.Role):
        guild = interaction.guild
        problem = role_problem(guild, role)
        if problem:
            return await interaction.response.send_message(embed=error_embed(problem, guild), ephemeral=True)

        set_value(guild.id, "bot_role", role.id)
        embed = make_embed(
            "✅  Bot Role Updated",
            "New bots will automatically receive this role when they join.",
            GREEN,
            guild,
        )
        embed.add_field(name="Role", value=role.mention, inline=True)
        embed.add_field(name="Applies to", value="🤖 Bots", inline=True)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ---------- /servertag ----------
    servertag = app_commands.Group(
        name="servertag",
        description="The tag shown at the start of member nicknames",
        guild_only=True,
        default_permissions=ADMIN,
    )

    @servertag.command(name="set", description="Set the tag added to nicknames (e.g. TAG)")
    @app_commands.describe(tag="ex. TAG | PlayerName, up to 10 characters")
    async def servertag_set(self, interaction: discord.Interaction, tag: str):
        guild = interaction.guild
        tag = tag.strip()
        if not tag or len(tag) > 10:
            return await interaction.response.send_message(
                embed=error_embed("The tag must be between **1 and 10** characters long.", guild),
                ephemeral=True,
            )

        set_value(guild.id, "tag", tag)
        embed = make_embed(
            "🏷️  Server Tag Updated",
            "Everyone who joins from now on will get this tag in front of their name.",
            BLURPLE,
            guild,
        )
        embed.add_field(name="Tag", value=f"`{tag}`", inline=True)
        embed.add_field(name="Preview", value=f"`{build_nick(tag, 'PlayerName')}`", inline=True)
        embed.add_field(
            name="Next step",
            value="Run `/servertag all` to apply the tag to everyone already in the server.",
            inline=False,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @servertag.command(name="all", description="Apply the server tag to every member")
    async def servertag_all(self, interaction: discord.Interaction):
        guild = interaction.guild
        tag = get_config(guild.id).get("tag")
        if not tag:
            return await interaction.response.send_message(
                embed=error_embed("No tag has been set yet. Use `/servertag set` first.", guild),
                ephemeral=True,
            )

        await interaction.response.send_message(
            embed=make_embed(
                "⏳  Applying Tag...",
                f"Updating nicknames to `{tag} | Name`. This can take a while on big servers.",
                GOLD,
                guild,
            ),
            ephemeral=True,
        )

        done = skipped = 0
        for member in guild.members:
            # remove any old tag, rebuild from the default name
            new_nick = build_nick(tag, default_name(member))
            if member.id == guild.owner_id or member.nick == new_nick:
                skipped += 1
                continue
            try:
                await member.edit(nick=new_nick, reason="/servertag all")
                done += 1
            except (discord.Forbidden, discord.HTTPException):
                skipped += 1
            await asyncio.sleep(0.5)  # avoid rate limits

        embed = make_embed(
            "✅  Tag Applied",
            f"Finished applying `{tag}` to the server.",
            GREEN,
            guild,
        )
        embed.add_field(name="Updated", value=f"**{done}**", inline=True)
        embed.add_field(name="Skipped", value=f"**{skipped}**", inline=True)
        embed.add_field(name="Total", value=f"**{done + skipped}**", inline=True)
        embed.add_field(
            name="Why skipped?",
            value="Server owner, members with a role above mine, or nicknames that were already correct.",
            inline=False,
        )
        await interaction.edit_original_response(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(ServerConfig(bot))
