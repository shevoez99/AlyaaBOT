import discord
from discord import app_commands
from discord.ext import commands


class AnnouncementModal(discord.ui.Modal, title="📢 New Announcement"):
    ann_title = discord.ui.TextInput(
        label="Title (optional)",
        style=discord.TextStyle.short,
        placeholder="Announcement",
        required=False,
        max_length=100,
    )
    ann_message = discord.ui.TextInput(
        label="Message",
        style=discord.TextStyle.paragraph,
        placeholder="Type your announcement here. You can use many lines...",
        required=True,
        max_length=4000,
    )

    def __init__(self, channel: discord.TextChannel):
        super().__init__()
        self.channel = channel

    async def on_submit(self, interaction: discord.Interaction):
        title = self.ann_title.value.strip() or "Announcement"

        embed = discord.Embed(
            title=f"📢 {title}",
            description=self.ann_message.value,
            color=discord.Color.teal(),
            timestamp=discord.utils.utcnow(),
        )
        embed.set_footer(
            text=f"Announced by {interaction.user.name}",
            icon_url=interaction.user.display_avatar.url,
        )
        if interaction.guild and interaction.guild.icon:
            embed.set_thumbnail(url=interaction.guild.icon.url)

        try:
            await self.channel.send(embed=embed)
        except (discord.Forbidden, discord.HTTPException) as error:
            await interaction.response.send_message(
                f"❌ Failed to send the announcement: {error}", ephemeral=True
            )
            return

        await interaction.response.send_message(
            f"✅ Announcement sent to {self.channel.mention}!", ephemeral=True
        )

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        print(f"❌ Announcement modal error: {error}")
        if not interaction.response.is_done():
            await interaction.response.send_message(
                "❌ Something went wrong.", ephemeral=True
            )


class Announcement(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(
        name="announcement",
        description="Send an announcement embed to a channel",
    )
    @app_commands.describe(channel="Channel to send the announcement to")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def announcement(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
    ):
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                "❌ You need the Manage Server permission.", ephemeral=True
            )
            return

        perms = channel.permissions_for(interaction.guild.me)
        if not (perms.view_channel and perms.send_messages and perms.embed_links):
            await interaction.response.send_message(
                f"❌ I can't send embeds in {channel.mention}. "
                "Please give me View Channel, Send Messages and Embed Links.",
                ephemeral=True,
            )
            return

        await interaction.response.send_modal(AnnouncementModal(channel))


async def setup(bot):
    await bot.add_cog(Announcement(bot))
