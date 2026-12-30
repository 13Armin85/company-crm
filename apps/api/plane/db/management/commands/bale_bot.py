"""Optional, single-leader outbound poller on the CRM backend image."""
from contextlib import contextmanager
from pathlib import Path
import json
import signal
from threading import Event
from time import monotonic

from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone

from plane.app.integrations.bale.config import Config, enabled
from plane.app.integrations.bale.delivery import sweep, tick
from plane.app.integrations.bale.provider import BaleClient, BaleError
from plane.db.models import BaleCursor

HEALTH_PATH = Path("/tmp/crm-bale-health.json")
LEADER_KEY = "company-crm:bale-poller"


@contextmanager
def leadership():
    if connection.vendor != "postgresql":
        raise CommandError("The Bale poller requires PostgreSQL.")
    lease = connection.copy()
    try:
        with lease.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(hashtextextended(%s, 0)), pg_backend_pid()", [LEADER_KEY])
            acquired, backend = cursor.fetchone()
        if not acquired:
            raise CommandError("A Bale poller already holds this database's lease.")

        def check():
            with lease.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                if cursor.fetchone()[0] != backend:
                    raise CommandError("The Bale polling lease was lost.")

        yield check
    finally:
        lease.close()


class Command(BaseCommand):
    help = "Run the optional Bale poller or verify its outbound transport."
    requires_migrations_checks = True

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--check", action="store_true", help="Read getMe/getWebhookInfo without polling or sending.")
        group.add_argument("--health", action="store_true", help="Check the current poller's local heartbeat.")
        group.add_argument("--once", action="store_true", help="Run one cycle against the configured provider.")

    def handle(self, *args, **options):
        if options["health"]:
            self.check_health()
            return
        if not enabled() and not options["check"]:
            raise CommandError("Bale is disabled. Enable it explicitly in this environment.")
        try:
            config = Config.from_env()
        except ImproperlyConfigured as error:
            raise CommandError(str(error)) from None
        provider = BaleClient(config)
        try:
            if options["check"]:
                bot = self.provider_identity(provider)
                self.stdout.write(f"Bale API verified for bot id {bot['id']}; webhook inactive")
                return
            stop = Event()
            for signum in (signal.SIGINT, signal.SIGTERM):
                signal.signal(signum, lambda *_: stop.set())
            with leadership() as check:
                bot = self.provider_identity(provider)
                cursor, _ = BaleCursor.objects.get_or_create(name="bale", defaults={"provider_id": bot["id"]})
                if cursor.provider_id != bot["id"]:
                    raise CommandError("A different Bale bot owns the persisted cursor.")
                self.run_poller(config, provider, cursor, check, stop, options["once"])
        finally:
            provider.close()

    def provider_identity(self, provider):
        try:
            bot = provider.identity()
            if provider.webhook_active():
                raise CommandError("A Bale webhook is active. Review it before enabling polling.")
            return bot
        except BaleError as error:
            raise CommandError(f"Bale API check failed (code {error.code}).") from None

    def run_poller(self, config, provider, cursor, check, stop, once):
        next_sweep, failures = 0, 0
        while not stop.is_set() and enabled():
            if monotonic() >= next_sweep:
                sweep(config)
                next_sweep = monotonic() + 300
            try:
                received, processed, sent = tick(config, provider, cursor, ensure_leader=check, idle=not once)
                self.heartbeat(True, received, processed, sent)
                failures = 0
            except BaleError as error:
                failures += 1
                self.heartbeat(False, 0, 0, 0)
                self.stderr.write(f"bale_poll_retry code={error.code} consecutive={failures}")
                if once:
                    raise CommandError("The polling cycle failed.") from None
                stop.wait(max(error.retry_after, min(120, 2 ** min(failures, 7))))
            if once:
                return

    def heartbeat(self, ready, received, processed, delivered):
        data = {
            "at": timezone.now().isoformat(), "ready": ready,
            "received": received, "processed": processed, "delivered": delivered,
        }
        temp = HEALTH_PATH.with_suffix(".tmp")
        temp.write_text(json.dumps(data), encoding="utf-8")
        temp.replace(HEALTH_PATH)
        if received or processed or delivered:
            self.stdout.write("bale_cycle " + json.dumps(data))

    def check_health(self):
        from datetime import datetime, timedelta

        try:
            data = json.loads(HEALTH_PATH.read_text(encoding="utf-8"))
            fresh = datetime.fromisoformat(data["at"]) > timezone.now() - timedelta(minutes=3)
        except (OSError, ValueError, KeyError):
            fresh, data = False, {}
        if not fresh or not data.get("ready"):
            raise CommandError("The Bale poller is not ready.")
