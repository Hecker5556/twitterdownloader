from .twitterdownloader import Grok
import asyncio
import argparse
import os
import json
import logging
async def chatting(credentials, debug: bool = False, session_id: str = None):
    """example function to chat with grok in console"""
    a = '\n'
    logging.basicConfig(level=logging.DEBUG if debug else logging.INFO, format="[%(levelname)s] %(message)s")
    async with Grok(credentials=credentials, debug=True) as grok:
        if session_id:
            session_id = await grok.resume_chat(session_id)
        else:
            session_id = await grok.start_chat()
        print("session id:", session_id,)
        while True:
            you = str(await asyncio.to_thread(input, f"QUERY: "))
            if you == "id":
                new_session_id = str(await asyncio.to_thread(input, "session id: "))
                await grok.close_session()
                session_id = await grok.resume_chat(new_session_id)
                continue
            response = await grok.add_response(you)
            print("GROK: " + response['message'])
            if response.get('images'):
                print(f"Following images have been generated:{a}{a.join([x.get('fileName') for x in response.get('images')])}")
            if response.get("error"):
                print(f"Grok error message: {response.get('error')}")
def main():
    argparser = argparse.ArgumentParser()
    argparser.add_argument("credentials", help="Location containing credentials in JSON format, more on README.md")
    argparser.add_argument("--verbose", "-v", action="store_true", help="print every line received from grok")
    argparser.add_argument("--session-id", "-s", help="resume chat from existing session id")
    args = argparser.parse_args()
    if os.path.exists(args.credentials) is False:
        raise FileNotFoundError(f"Couldn't find credentials file")
    with open(args.credentials, "r") as f1:
        creds = json.load(f1)
    if (creds.get('guest_id') is None) or (creds.get('auth_token') is None) or (creds.get('csrf') is None):
        raise Exception(f"Credentials missing! Required: guest_id, auth_token, csrf, check README.md")
    try:
        asyncio.run(chatting(credentials=creds, debug=args.verbose, session_id=args.session_id))
    except KeyboardInterrupt:
        print("Exiting...")
if __name__ == "__main__":
    main()