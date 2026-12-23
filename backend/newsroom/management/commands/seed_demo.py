from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from newsroom import services
from newsroom.models import Challenge, Journalist, Revision, Story
from payments.models import Offer, Participant
from payments.services import pay, record_deposit

PASSWORD = "youbeware-demo"


class Command(BaseCommand):
    help = "Fill an empty development database with invented people and stories."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo data is for development only.")
        if User.objects.exists():
            raise CommandError("The database already has people in it. Delete db.sqlite3 first.")

        editor = User.objects.create_superuser("editor", "editor@example.com", PASSWORD)
        reader = User.objects.create_user("reader", "reader@example.com", PASSWORD)
        people = {}
        for username, name, beat, bio, funding, price in [
            ("mara", "Mara Oduya", "City contracts", "I read procurement files so you do not have to.",
             "Readers here pay for this work. I take no grants and no advertising.", 400),
            ("tomas", "Tomas Reyl", "Water and power", "Former plant operator. I film what I find.",
             "Readers here, and a part-time job teaching pipefitting.", 0),
        ]:  # fmt: skip
            user = User.objects.create_user(username, f"{username}@example.com", PASSWORD)
            people[username] = Journalist.objects.create(
                user=user, name=name, beat=beat, bio=bio, funding=funding, monthly_price_mg=price,
                work_samples="Demo", status=Journalist.Status.APPROVED,
            )  # fmt: skip

        tomas = self.story(
            people["tomas"], "report", "Demo: the Fennick pump station ran without a backup for eleven weeks", 0,
            "Maintenance logs show the second pump was offline from March to May. The utility says supply was never at risk.",
            "The second pump at Fennick was tagged out on 4 March.\n\nThe maintenance log, which the utility released on request, "
            "shows no work on it until 21 May. For those eleven weeks the town ran on a single pump.\n\nThe utility says a mobile "
            "unit could have been brought in within a day. The log does not mention one.",
            [{"kind": "document", "description": "Fennick maintenance log, March to May", "url": "", "why_anonymous": ""},
             {"kind": "first_hand", "description": "Two visits to the station, 2 and 19 May", "url": "", "why_anonymous": ""}],
            "I called the utility twice and quote its answer in the story.",
        )  # fmt: skip
        self.story(
            people["mara"], "report", "Demo: one bidder, nine contracts, and a rule nobody applied", 120,
            "Nine street-lighting contracts went to a single bidder. City rules call for a second look when that happens.",
            "Each contract file holds one bid.\n\nThe city's own rules say a single bid must go back to committee. "
            "None of the nine did.",
            [{"kind": "document", "description": "Nine contract files from the city clerk", "url": "", "why_anonymous": ""},
             {"kind": "on_record", "description": "Interview with the deputy clerk", "url": "", "why_anonymous": ""},
             {"kind": "anonymous", "description": "A current purchasing employee", "url": "",
              "why_anonymous": "They could lose their job. I have seen their staff badge."}],
            "The clerk's office answered on the record. The bidder did not reply to three emails.",
        )  # fmt: skip
        self.story(
            people["mara"], "opinion", "Demo: publish the bids before the vote, not after", 0,
            "The files are already digital. Waiting until after the vote is a choice.",
            "A public record that arrives after the decision is a souvenir.\n\nPost the bids a week before the vote.",
            [], "",
        )  # fmt: skip

        Challenge.objects.create(
            story=tomas, reader=reader, revision_number=1, claim="The second pump was tagged out on 4 March",
            evidence="Page 3 of the log is dated 6 March, not 4 March.",
        )  # fmt: skip
        services.revise(
            tomas, {"body": tomas.body.replace("4 March", "6 March")}, Revision.Reason.CORRECTION,
            "The pump was tagged out on 6 March. The first version said 4 March.",
        )  # fmt: skip

        record_deposit(Participant.for_user(reader).account, 5000, "DEMO-0001", editor)
        offer = pay(
            Participant.for_user(reader), Participant.for_user(people["tomas"].user), Offer.Kind.TIP, 100, "demo-tip"
        )
        self.stdout.write(f"Demo tip: {offer.status}. Sign in as editor, reader, mara or tomas with '{PASSWORD}'.")

    def story(self, journalist, kind, title, price, summary, body, sources, reply):
        return services.publish(
            Story.objects.create(
                journalist=journalist, kind=kind, title=title, price_mg=price, summary=summary, body=body,
                sources=sources, reply_sought=reply, conflicts="None.", original_work=True,
            )  # fmt: skip
        )
