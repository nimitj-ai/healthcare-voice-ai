#!/usr/bin/env python3
"""
Script to generate or upload ElevenLabs Conversational AI Agent configuration.
Usage:
    python infrastructure/scripts/export_agent_config.py --backend-url https://your-public-url.ngrok-free.app
"""
import argparse
import json
import os
import sys

# Add backend to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../backend")))

from app.tools.elevenlabs_tools import get_agent_config


def main():
    parser = argparse.ArgumentParser(description="Export ElevenLabs Agent Configuration")
    parser.add_argument(
        "--backend-url",
        default="http://localhost:8000",
        help="Public base URL where your backend is hosted (e.g. ngrok or deployed domain)"
    )
    parser.add_argument(
        "--output",
        default="elevenlabs_agent_config.json",
        help="Filepath to write the config JSON to"
    )
    args = parser.parse_args()

    config = get_agent_config(args.backend_url)
    with open(args.output, "w") as f:
        json.dump(config, f, indent=2)

    print(f"✅ Successfully exported ElevenLabs agent config to: {args.output}")
    print(f"Backend webhook base URL set to: {args.backend_url}")
    print("\nNext steps in ElevenLabs dashboard:")
    print("1. Go to https://elevenlabs.io/app/conversational-ai")
    print("2. Create or open your agent")
    print("3. In Tools / Webhooks, import the webhooks from this JSON")


if __name__ == "__main__":
    main()
