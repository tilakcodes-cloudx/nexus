import json
import asyncio
import subprocess
from channels.generic.websocket import AsyncWebsocketConsumer


class ThreatFeedConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        await self.accept()
        self.tail_task = asyncio.create_task(self.tail_logs())

    async def disconnect(self, close_code):
        self.tail_task.cancel()

    async def tail_logs(self):
        """
        Tails fail2ban.log live, parses ban/unban events, and pushes
        them to the connected dashboard client as they happen.
        """
        process = await asyncio.create_subprocess_exec(
            "tail", "-F", "-n", "0", "/var/log/fail2ban.log",
            stdout=asyncio.subprocess.PIPE,
        )
        try:
            while True:
                line = await process.stdout.readline()
                if not line:
                    break
                decoded = line.decode().strip()
                event = self.parse_line(decoded)
                if event:
                    await self.send(text_data=json.dumps(event))
        except asyncio.CancelledError:
            process.kill()
            raise

    def parse_line(self, line: str):
        if "Ban " in line and "nexus-honeypot" in line:
            ip = line.split("Ban ")[-1].strip()
            return {"type": "ban", "ip": ip, "jail": "nexus-honeypot", "raw": line}
        if "Unban " in line and "nexus-honeypot" in line:
            ip = line.split("Unban ")[-1].strip()
            return {"type": "unban", "ip": ip, "jail": "nexus-honeypot", "raw": line}
        if "Found" in line and "nexus-honeypot" in line:
            parts = line.split("Found")[-1].strip().split()
            ip = parts[0] if parts else "unknown"
            return {"type": "attempt", "ip": ip, "jail": "nexus-honeypot", "raw": line}
        return None
