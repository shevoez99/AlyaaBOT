import discord
from discord.ext import commands

from tagutils import build_nick, default_name, get_config, strip_tag


class AutoJoin(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ---------- when a member joins: tag + role ----------
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        guild = member.guild
        cfg = get_config(guild.id)

        # tag (applies to both players and bots)
        tag = cfg.get("tag")
        if tag and member.id != guild.owner_id:
            try:
                await member.edit(
                    nick=build_nick(tag, default_name(member)), reason="Auto tag on join"
                )
            except (discord.Forbidden, discord.HTTPException):
                pass

        # role: bots get botrole, players get serverrole
        role_id = cfg.get("bot_role") if member.bot else cfg.get("player_role")
        if role_id:
            role = guild.get_role(role_id)
            if role:
                try:
                    await member.add_roles(role, reason="Autorole on join")
                except (discord.Forbidden, discord.HTTPException):
                    pass

    # ---------- when a nickname changes: re-apply the tag ----------
    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        if before.nick == after.nick:
            return

        guild = after.guild
        tag = get_config(guild.id).get("tag")
        if not tag or after.id == guild.owner_id:
            return

        if after.nick is None:
            base = default_name(after)  # nick was reset, so use the default name
        else:
            base = strip_tag(after.nick, tag) or default_name(after)

        expected = build_nick(tag, base)
        if after.nick == expected:
            return  # already correct, so we don't trigger an endless loop

        try:
            await after.edit(nick=expected, reason="Keep server tag")
        except (discord.Forbidden, discord.HTTPException):
            pass


async def setup(bot: commands.Bot):
    await bot.add_cog(AutoJoin(bot))
