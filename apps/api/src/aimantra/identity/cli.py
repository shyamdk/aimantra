"""Host-laptop commands (F1): `make create-owner EMAIL=…` and `make login-link EMAIL=…`.

They talk to the database directly, so only someone at the host laptop can run them."""

from __future__ import annotations

import argparse
import sys

from aimantra.core.config import get_settings
from aimantra.core.db import session_factory
from aimantra.identity import service
from aimantra.identity.service import LOGIN_LINK_MINUTES, IdentityError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="aimantra-admin")
    sub = parser.add_subparsers(dest="command", required=True)
    p_owner = sub.add_parser("create-owner", help="create the first Owner (or make someone an Owner)")
    p_owner.add_argument("email")
    p_link = sub.add_parser("login-link", help="print a one-time sign-in link (15 minutes)")
    p_link.add_argument("email")
    args = parser.parse_args(argv)

    with session_factory()() as db:
        try:
            if args.command == "create-owner":
                user = service.create_owner(db, args.email)
                db.commit()
                print(f"{user.email} is an Owner. Sign in with Google at {get_settings().origins[0]}/signin")
            else:
                token = service.create_login_link(db, args.email)
                db.commit()
                print(f"One-time sign-in link for {args.email} ({LOGIN_LINK_MINUTES} min, works once):")
                print(f"{get_settings().origins[0]}/api/auth/link/{token}")
        except IdentityError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
