import aiohttp, json, asyncio, re, os
from datetime import datetime, timedelta
from aiohttp_socks import ProxyConnector
from html import unescape
from urllib.parse import quote
from typing import Literal
import mimetypes
from tqdm import tqdm
import aiofiles
import uuid
import logging
from copy import deepcopy
LINKPATTERNS = [r'https://(?:x)?(?:twitter)?\.com/(?:.*?)/status/(\d*?)/?$', r'https://(?:x)?(?:twitter)?\.com/(?:.*?)/status/(\d*?)/(?:.*?)/\d$']
MAX_FIELD_SIZE = 25000
base = os.path.dirname(os.path.abspath(__file__))
if not os.path.exists(os.path.join(base, 'features.json')):
    with open(os.path.join(base, 'features.json'), 'w') as f1:
        f1.write("""{"rweb_video_screen_enabled":false,"rweb_cashtags_enabled":true,"responsive_web_jetfuel_supplementary_frame_enabled":false,"profile_label_improvements_pcf_label_in_post_enabled":true,"responsive_web_profile_redirect_enabled":true,"rweb_tipjar_consumption_enabled":false,"verified_phone_label_enabled":false,"creator_subscriptions_tweet_preview_api_enabled":true,"responsive_web_graphql_timeline_navigation_enabled":true,"premium_content_api_read_enabled":false,"communities_web_enable_tweet_community_results_fetch":true,"c9s_tweet_anatomy_moderator_badge_enabled":true,"responsive_web_grok_analyze_button_fetch_trends_enabled":false,"responsive_web_grok_analyze_post_followups_enabled":true,"rweb_cashtags_composer_attachment_enabled":true,"responsive_web_jetfuel_frame":true,"rweb_sports_post_context_enabled":true,"x_elections_post_context_enabled":true,"responsive_web_grok_share_attachment_enabled":true,"responsive_web_grok_annotations_enabled":true,"articles_preview_enabled":true,"responsive_web_edit_tweet_api_enabled":true,"rweb_conversational_replies_downvote_enabled":false,"graphql_is_translatable_rweb_tweet_is_translatable_enabled":true,"view_counts_everywhere_api_enabled":true,"longform_notetweets_consumption_enabled":true,"responsive_web_twitter_article_tweet_consumption_enabled":true,"content_disclosure_indicator_enabled":true,"content_disclosure_ai_generated_indicator_enabled":true,"responsive_web_grok_show_grok_translated_post":true,"responsive_web_grok_analysis_button_from_backend":true,"post_ctas_fetch_enabled":true,"freedom_of_speech_not_reach_fetch_enabled":true,"standardized_nudges_misinfo":true,"tweet_with_visibility_results_prefer_gql_limited_actions_policy_enabled":true,"longform_notetweets_rich_text_read_enabled":true,"longform_notetweets_inline_media_enabled":false,"responsive_web_nested_quote_preview_enabled":true,"responsive_web_grok_image_annotation_enabled":true,"responsive_web_grok_imagine_annotation_enabled":true,"responsive_web_made_on_x_label_enabled":false,"responsive_web_grok_community_note_auto_translation_is_enabled":true,"responsive_web_enhance_cards_enabled":false}""")
with open(os.path.join(base, "features.json"), "r") as f1:
    FEATURES = json.load(f1)
if not os.path.exists(os.path.join(base, "features_birdwatch.json")):
    with open(os.path.join(base, "features_birdwatch.json"), "w") as f1:
        f1.write("""{"responsive_web_birdwatch_media_notes_enabled":true,"responsive_web_birdwatch_url_notes_enabled":false,"responsive_web_grok_community_note_translation_is_enabled":false,"responsive_web_birdwatch_fast_notes_badge_enabled":false,"responsive_web_birdwatch_live_note_enabled":false,"responsive_web_birdwatch_note_internal_insights_enabled":false,"responsive_web_grok_community_note_auto_translation_is_enabled":false,"responsive_web_graphql_timeline_navigation_enabled":true,"profile_label_improvements_pcf_label_in_post_enabled":true,"responsive_web_profile_redirect_enabled":false,"rweb_tipjar_consumption_enabled":true,"verified_phone_label_enabled":false,"responsive_web_graphql_skip_user_profile_image_extensions_enabled":false}""")
with open(os.path.join(base, "features_birdwatch.json"), "r") as f1:
    FEATURES_BIRDWATCH = json.load(f1)

logger = logging.getLogger(__name__)
logger.addHandler(logging.NullHandler())
class TwitterDownloader():
    def _give_connector(self, proxy: str):
        import ssl
        import certifi
        ssl_ctx = ssl.create_default_context(cafile=certifi.where())
        return aiohttp.TCPConnector(ssl=ssl_ctx) if not proxy else ProxyConnector.from_url(proxy, ssl=ssl_ctx)
    @staticmethod
    def serovalParseHelper(records: dict[str, dict|str], mapEntry: dict):
        result = {}
        if mapEntry.get("counts"):
            counts = records.get(mapEntry.get("counts").get("__ref"))
            result['likes'] = counts.get('favorite_count')
            result['bookmarks'] = counts.get('bookmark_count')
            result['replies'] = counts.get('reply_count')
            result['retweets'] = counts.get('retweet_count')
        if mapEntry.get("core"):
            core = records.get(mapEntry.get("core").get("__ref"))
            user_results = records.get(records.get(core.get("user_results").get("__ref")).get("result").get("__ref"))
            core_user = records.get(user_results.get("core").get("__ref"))
            avatar = records.get(user_results.get("avatar").get("__ref")).get("image_url")
            result['author'] = {
                'nick': core_user.get("name"),
                'username': core_user.get("screen_name"),
                'avatar': avatar,
                'link': f'https://x.com/{core_user.get("screen_name")}'
            }
        result['medias'] = []
        if mapEntry.get("media_entities2"):
            media = mapEntry.get("media_entities2").get("__refs")
            for i in media:
                mediaEntry = records.get(i)
                mediaInfo = {
                    'type': mediaEntry.get('type')
                }
                if (mediaInfo['type'] == 'video' or mediaInfo['type'] == 'animated_gif'):
                    mediaInfo.update({
                        'variants': [],
                        'thumbnail': mediaEntry.get("media_url_https"),
                    })
                    video_info = records.get(mediaEntry.get("video_info").get("__ref"))
                    mediaInfo['duration_millis'] = video_info.get("duration_millis")
                    for j in video_info.get('variants').get('__refs'):
                        video_variant = records.get(j)
                        mediaInfo['variants'].append(video_variant)
                elif mediaInfo['type'] == 'photo':
                    mediaInfo['url'] = mediaEntry.get("media_url_https")
                original_info = records.get(mediaEntry.get("original_info").get("__ref"))
                mediaInfo['width'] = original_info.get("width")
                mediaInfo['height'] = original_info.get("height")
                result['medias'].append(mediaInfo)
        if mapEntry.get("quoted_tweet_results"):
            if records.get(mapEntry.get("quoted_tweet_results").get("__ref")).get("result"):
                quoted_tweet = records.get(records.get(mapEntry.get("quoted_tweet_results").get("__ref")).get("result").get("__ref"))
                if quoted_tweet.get("unavailable_reason"):
                    result['quoted'] = {
                        'error': quoted_tweet.get("unavailable_reason"),
                    }
                else:
                    quoted_info = TwitterDownloader.serovalParseHelper(records, quoted_tweet)
                    result['quoted'] = quoted_info
            else:
                result['quoted'] = {
                    'link': f"https://x.com/{result['author']['username']}/status/{records.get(mapEntry.get('quoted_tweet_results').get('__ref')).get('rest_id')}"
                }
        if mapEntry.get("reply_to_results"):
            replyingto = records.get(mapEntry.get("reply_to_results").get("__ref"))
            if replyingto.get("unavailable_reason"):
                result['replying_to'] = {
                    'error': replyingto.get("unavailable_reason")
                }
            else:
                url = f"https://x.com/{result['author']['username']}/status/{replyingto.get('rest_id')}"
                result['replying_to'] = {
                    'link': url
                }
        if mapEntry.get("details"):
            details = records.get(mapEntry.get("details").get("__ref"))
            result['full_text'] = details.get("full_text")
            result['date_posted'] = int(details.get("created_at_ms", 0) / 1000)
        if mapEntry.get("birdwatch_pivot"):
            birdwatch = records.get(mapEntry.get("birdwatch_pivot").get("__ref"))
            result['added_context'] = {
                'url': birdwatch.get("destination_url"),
                "text": records.get(records.get(birdwatch.get("note").get("__ref")).get("summary").get("__ref")).get("text")
            }
        if mapEntry.get("views"):
            result['views'] = records.get(mapEntry.get("views").get("__ref")).get("count")
        return result
    @staticmethod
    def beforeDehydrationHelper(data: dict, is_quoted: bool = False):
        if is_quoted is False:
            by_rest_id = TwitterDownloader.find(data['dehydratedData']['messagesBeforeDehydration'], "tweet_result_by_rest_id")
            if by_rest_id is None or by_rest_id.get('result') is None:
                raise Exception("Post not available, reason unknown")
            tweet_result = by_rest_id['result']
        else:
            tweet_result = data['result']
        if tweet_result.get("tombstone"):
            return {
                'error': f"Error: {tweet_result['tombstone'].get('__typename')}, {tweet_result['tombstone'].get('text', {}).get('text', '')}"
            }
        if tweet_result['core']['user_results']['result'].get('core') is None:
            return {
                'link': f'https://x.com/i/status/{tweet_result["rest_id"]}'
            }
        counts = tweet_result.get('counts', {})
        result = {
            'author': {
                'username': tweet_result['core']['user_results']['result']['core'].get('screen_name'),
                'nick': tweet_result['core']['user_results']['result']['core'].get('name'),
                'avatar': tweet_result['core']['user_results']['result'].get('avatar', {}).get('image_url'),
                'link': f"https://x.com/{tweet_result['core']['user_results']['result']['core'].get('screen_name', '')}"
            },
            'likes': counts.get('favorite_count'),
            'bookmarks': counts.get('bookmark_count'),
            'quotes': counts.get('quote_count'),
            'replies': counts.get('reply_count'),
            'retweets': counts.get('retweet_count'),
            'views': tweet_result.get('views', {}).get('count'),
            'full_text': tweet_result.get('note_tweet', {}).get('note_tweet_results', {}).get('result', {}).get('text'),
            'medias': tweet_result.get('media_entities2'),
            'link': f"https://x.com/{tweet_result['core']['user_results']['result']['core']['screen_name']}/status/{by_rest_id['rest_id'] if is_quoted is False else data['rest_id']}",
            'date_posted': int(tweet_result.get('details', {}).get("created_at_ms", 0) / 1000),
        }
        if result.get('full_text') is None:
            result['full_text'] = tweet_result.get('details', {}).get('full_text')
        if tweet_result.get('quoted_tweet_results'):
            if tweet_result['quoted_tweet_results']['result'].get('unavailable_reason'):
                result['quoted'] = {
                    'error': tweet_result['quoted_tweet_results']['result'].get('unavailable_reason'),
                }
            else:
                result['quoted'] = TwitterDownloader.beforeDehydrationHelper(tweet_result.get('quoted_tweet_results'), True)
        if tweet_result.get('reply_to_user_results'):
            result['replying_to'] = {
                'link': f"https://x.com/{tweet_result['reply_to_user_results']['result']['core']['screen_name']}/status/{tweet_result['reply_to_results']['rest_id']}"
            }
        if tweet_result.get('birdwatch_pivot'):
            result['added_context'] = {
                'url': tweet_result['birdwatch_pivot'].get("destination_url"),
                "text": TwitterDownloader.find(tweet_result, "note").get("summary", {}).get("text")
            }
        return result
    @staticmethod
    def serovalParse(data: dict):
        if data['dehydratedData'].get('relayRecords'):
            records: dict[str, dict|str] = data['dehydratedData']['relayRecords']
            mapEntry = None
            for key, value in records['client:root'].items():
                if isinstance(value, dict) and "tweet_result" in key:
                    mapEntry = records.get(records.get(value['__ref']).get("result").get("__ref"))
                    break
            result = TwitterDownloader.serovalParseHelper(records, mapEntry)
        elif data['dehydratedData'].get('messagesBeforeDehydration'):
            graphql_response = None
            for i in data['dehydratedData']['messagesBeforeDehydration']:
                if i.get("kind") == "GraphQLRequestStream.Completed" or i.get("kind") == 1:
                    if i["result"]["kind"] != "Result.Ok" and i['result']['kind'] != 0:
                        raise Exception(f"Graphql request result not Ok: {json.dumps(i, ensure_ascii=False)}")
                    graphql_response = json.loads(i["result"]["value"])
                    break
            check = TwitterDownloader.find(data['dehydratedData']['messagesBeforeDehydration'], "tweet_result_by_rest_id")
            if check is None and graphql_response is None:
                raise Exception(f"Couldn't find graphql response")
            elif check is None:
                data['dehydratedData']['messagesBeforeDehydration'] = graphql_response
            result = TwitterDownloader.beforeDehydrationHelper(data)
        return result
    def __init__(self, proxy: str = None, debug: bool = False, credentials: dict[str, str] = None, session: aiohttp.ClientSession = None):
        self.proxy = proxy
        self.debug = debug
        self.base_url = "https://video.twimg.com"
        self.subtitles = None
        self.no_ffmpeg = False
        self.authenticated = False
        self.session = session
        self.close_session = session is None
        if credentials is not None:
            if (credentials.get('guest_id') is None) or (credentials.get('auth_token') is None) or (credentials.get('ct0') is None):
                raise Exception(f"Credentials missing! Required: guest_id, auth_token, ct0, check README.md")
            self.csrf = credentials.get('ct0')
            self.auth_token = credentials.get('auth_token')
            self.guest_id = credentials.get('guest_id')
            self.cookies = {
                'guest_id': self.guest_id,
                'auth_token': self.auth_token,
                'ct0': self.csrf,
            }
            self.authenticated = True
    async def __aenter__(self):
        if self.session is None:
            self.session = aiohttp.ClientSession(
                connector=self._give_connector(self.proxy)
            )    
        return self
    async def __aexit__(self, exc_type, exc, tb):
        if self.close_session:
            await self.session.close()
    @staticmethod
    def rawParse(data: dict):
        post = data['entities']['tweets']['entities'][(list(data['entities']['tweets']['entities'].keys())[0])]
        info = {}
        info['medias'] = post.get("entities", {}).get("media")
        authorInfo = data['entities']['users']['entities'][(list(data['entities']['users']['entities'].keys())[0])]
        info['author'] = {
            'username': authorInfo.get("screen_name"),
            'nick': authorInfo.get("name"),
            'link': f'https://x.com/{authorInfo.get("screen_name")}' if authorInfo.get("screen_name") else None,
            'avatar': authorInfo.get("profile_image_url_https"),
        }
        info['likes'] = post.get("favorite_count")
        info['bookmarks'] = post.get("bookmark_count")
        info['replies'] = post.get("reply_count")
        info['retweets'] = post.get("retweet_count")
        if post.get("in_reply_to_status_id_str") is not None:
            info['replying_to'] = {'link': f'https://x.com/{post.get("in_reply_to_screen_name")}/status/{post.get("in_reply_to_status_id_str")}'}
        if post.get("quoted_status_result") or post.get("is_quote_status"):
            info['quoted'] = {'link': post.get('quoted_status_permalink').get('expanded')}
        info['link'] = f"https://x.com/{info['author']['username']}/status/{post['id_str']}"
        info['date_posted'] = post.get("created_at").replace("Z", "+00:00")
        if info.get("birdwatch_pivot"):
            note_url = info['birdwatch_pivot'].get('destinationUrl')
            info['added_context'] = {'url': note_url, 'text': post['birdwatch_pivot']['subtitle']['text'], 'authenticated_fetch': False}
        info['nsfw'] = post.get("possibly_sensitive")
        return info
    async def download(self, link: str, max_size: int = None, return_media_url: bool = False, video_format: Literal['direct', 'dash'] = 'direct', caption_videos: bool = False):
        self.tweet_id = None
        for ptn in LINKPATTERNS:
            if id := re.search(ptn, link.split("?")[0]):
                self.tweet_id = id.group(1)
                self.link = id.group(0)
                break
        if not self.tweet_id:
            raise ValueError(f"Couldn't find links!")
        if not hasattr(self, "headers"):
            self.headers = {
                'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/jxl,image/avif,image/webp,image/apng,*/*;q=0.8',
                'accept-language': 'en-US,en;q=0.9',
                'cache-control': 'max-age=0',
                'priority': 'u=1, i',
                'sec-fetch-dest': 'empty',
                'sec-fetch-mode': 'same-origin',
                'sec-fetch-site': 'same-origin',
                'sec-gpc': '1',
                'upgrade-insecure-requests': '1',
                'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36',
            }
        params = {
            'variables': json.dumps({"restId":self.tweet_id,"withFocalTweet":True,"__relay_internal__pv__xclientsfeaturesappviewerisloggedinrelayprovider":False,"__relay_internal__pv__replydownvoteenabledrelayprovider":False,"__relay_internal__pv__xclientsfeaturestweetcomponentspostctapostctafetchenabledrelayprovider":True,"__relay_internal__pv__xclientsfeaturestweetcomponentsgrokanalyzepostrelayprovider":True,"__relay_internal__pv__xclientsfeaturestranslationgroktranslatedpostenabledrelayprovider":True,"__relay_internal__pv__xclientsfeaturestranslationnoteautotranslationenabledrelayprovider":True,"__relay_internal__pv__brandpartnerlabelenabledrelayprovider":False,"__relay_internal__pv__brandpartnerreviewenabledrelayprovider":False,"__relay_internal__pv__xclientsfeaturestweetcomponentsmediavideochaptersfetchenabledrelayprovider":False,"__relay_internal__pv__composerv2enabledrelayprovider":False,"__relay_internal__pv__xclientsfeaturestweetliveeventpostcontextliveeventpostcontextenabledrelayprovider":True,"__relay_internal__pv__xclientsfeaturestweetsportspostcontextenabledrelayprovider":True}),
        }
        if self.authenticated:
            self.headers['x-csrf-token'] = self.csrf
            self.headers.update({'x-twitter-active-user': 'yes'})
            params.update({'features': '{"rweb_video_screen_enabled":false,"rweb_cashtags_enabled":true,"responsive_web_jetfuel_supplementary_frame_enabled":false,"profile_label_improvements_pcf_label_in_post_enabled":true,"responsive_web_profile_redirect_enabled":true,"rweb_tipjar_consumption_enabled":false,"verified_phone_label_enabled":false,"creator_subscriptions_tweet_preview_api_enabled":true,"responsive_web_graphql_timeline_navigation_enabled":true,"premium_content_api_read_enabled":false,"communities_web_enable_tweet_community_results_fetch":true,"c9s_tweet_anatomy_moderator_badge_enabled":true,"responsive_web_grok_analyze_button_fetch_trends_enabled":false,"responsive_web_grok_analyze_post_followups_enabled":true,"rweb_cashtags_composer_attachment_enabled":true,"responsive_web_jetfuel_frame":true,"rweb_sports_post_context_enabled":true,"x_elections_post_context_enabled":true,"responsive_web_grok_share_attachment_enabled":true,"responsive_web_grok_annotations_enabled":true,"articles_preview_enabled":true,"responsive_web_edit_tweet_api_enabled":true,"rweb_conversational_replies_downvote_enabled":false,"graphql_is_translatable_rweb_tweet_is_translatable_enabled":true,"view_counts_everywhere_api_enabled":true,"longform_notetweets_consumption_enabled":true,"responsive_web_twitter_article_tweet_consumption_enabled":true,"content_disclosure_indicator_enabled":true,"content_disclosure_ai_generated_indicator_enabled":true,"responsive_web_grok_show_grok_translated_post":true,"responsive_web_grok_analysis_button_from_backend":true,"post_ctas_fetch_enabled":true,"freedom_of_speech_not_reach_fetch_enabled":true,"standardized_nudges_misinfo":true,"tweet_with_visibility_results_prefer_gql_limited_actions_policy_enabled":true,"longform_notetweets_rich_text_read_enabled":true,"longform_notetweets_inline_media_enabled":false,"responsive_web_nested_quote_preview_enabled":true,"responsive_web_grok_image_annotation_enabled":true,"responsive_web_grok_imagine_annotation_enabled":true,"responsive_web_made_on_x_label_enabled":false,"responsive_web_grok_community_note_auto_translation_is_enabled":true,"responsive_web_enhance_cards_enabled":false}',
                        'fieldToggles': '{"withPayments":false,"withDmBlocks":false,"withArticleRichContentState":true,"withArticlePlainText":false,"withArticleSummaryText":true,"withArticleVoiceOver":true,"withGrokAnalyze":false,"withDisallowedReplyControls":false}',})
        if not hasattr(self, "session"):
            raise Exception(f"Create class instance with `async with TwitterDownloader() as td` or provide session")

        if self.authenticated:
            self.headers['x-csrf-token'] = self.csrf
        await self._get_bearer_token()
        if (not hasattr(self, "restid") or not isinstance(self.restid, str)) or (not hasattr(self, "tweetdetail") or not isinstance(self.tweetdetail, str) or (not hasattr(self, "fetchnote") or not isinstance(self.fetchnote, str))):
            if not os.path.exists(os.path.join(base, "apiurls.json")):
                self.restid, self.tweetdetail, self.fetchnote = await self._get_api_url()
            else:
                async with aiofiles.open(os.path.join(base, "apiurls.json"), "r") as f1:
                    thejson = json.loads(await f1.read())
                    try:
                        self.restid, self.tweetdetail, self.fetchnote = thejson["restid"], thejson["tweetdetail"], thejson['fetchnote']
                    except KeyError:
                        self.restid, self.tweetdetail, self.fetchnote = await self._get_api_url()
        self.headers['authorization'] = self.bearer
        guestoken = await self._get_guest_token()
        if not hasattr(self, "cookies"):
            self.cookies = {
                'gt': guestoken
            }
        self.headers['x-guest-token'] = guestoken
        async with self.session.get(self.restid, cookies=self.cookies,params=params, headers=self.headers, ) as r:
            if self.debug:
                with open(os.path.join(base, "response.json"), "w") as f1:
                    f1.write(await r.text())
            a = await r.json()
        if not a.get('data'):
            if self.debug:
                print(a['errors'])
            if "guest" in a['errors'][0]['message']:
                os.remove(os.path.join(base, "guesttoken.txt"))
                guestoken = await self._get_guest_token()
                self.cookies["gt"] = guestoken
                self.headers['x-guest-token'] = guestoken
            elif "token" in a['errors'][0]['message']:
                os.remove(os.path.join(base, "bearer_token.txt"))
                await self._get_bearer_token()
            else:
                new_features = a['errors'][0]['message'].split(': ')[1].split(', ')
                for ft in new_features:
                    if self.debug:
                        print(f"adding new feature {ft} to features")
                    FEATURES[ft] = True
                async with aiofiles.open(os.path.join(base, 'features.json'), 'w') as f1:
                    await f1.write(json.dumps(FEATURES, f1))
            params = {
                'variables': json.dumps({"tweetId":self.tweet_id,"withCommunity":False,"includePromotedContent":False,"withVoice":False}),
                'features': json.dumps(FEATURES)
            }
            async with self.session.get(self.restid, cookies=self.cookies, headers=self.headers, params=params, ) as r:
                a = await r.json()
                if self.debug:
                    with open(os.path.join(base, "response.json"), "w") as f1:
                        json.dump(a, f1) 
        if self.authenticated:
            result = await self._get_authenticated_tweet()
        else:
            result = await self._get_unauthenticated_tweet()
        
        # Legacy stuff:
        # else:
        #     scriptPattern = r"</svg></div><script(?:.*?)class=\"\$tsr\"(?:.*?)>([\s\S]*?)</script>"
        #     rawPattern = r"window\.__INITIAL_STATE__=(\{.*?\}\}\}),"
        #     script = None
        #     scripts = None
        #     raw = None
        #     async with self.session.get(link, headers=self.headers) as r:
        #         response = await r.text("utf-8")
        #         script = await asyncio.to_thread(re.search, scriptPattern, response)
        #         if not script:
        #             scripts = await asyncio.to_thread(re.findall, r"<script[^>]*>([\s\S]*?)</script>", response)
        #             if not scripts:
        #                 raw = await asyncio.to_thread(re.search, rawPattern, response)
        #                 if not raw:
        #                     raise Exception("Couldnt find post info anonymously, use credentials")
        #     if script:
        #         script = script.group(1)
        #         process = await asyncio.subprocess.create_subprocess_exec("node", *[os.path.join(base, "extractJson.js")], stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
        #         stdout, stderr = await process.communicate(script.encode())
        #         if (process.returncode != 0):
        #             raise Exception("Errored in extracting json from source")
        #         jsonResponse = await asyncio.to_thread(json.loads, stdout)
        #         async with aiofiles.open("newjson.json", "wb") as f1:
        #             await f1.write(stdout)
        #         if (jsonResponse['matches'][1]['s'] != "success"):
        #             raise Exception(f"Errored when fetching post: {jsonResponse['matches'][1]['s']}")
        #         if (jsonResponse['matches'][1].get('l', {}).get('metadata', {}).get('status', '') == 'unavailable'):
        #             raise Exception(f"Errored when fetching post: {jsonResponse['matches'][1]['l']['metadata']['text']}")
        #         result = self.serovalParse(jsonResponse)
        #         await self._parse_seroval_videos(result['medias'])
        #         if result.get("quoted") is not None and len(result.get("quoted").get("medias", [])) > 0:
        #             await self._parse_seroval_videos(result['quoted']['medias'])
        #     elif scripts is not None:
        #         tsr_scripts = []
        #         for match in scripts:
        #             code = match.strip()
        #             if (await asyncio.to_thread(re.search, r'\$R\s*=|self\.\$R|\$_TSR|GraphQLRequestStream|tsr-stream-part|\$R\[\d+\]\.next', code)):
        #                 code = await asyncio.to_thread(re.sub, r'\{let s=document\.currentScript[\s\S]*$', '', code)
        #                 code = await asyncio.to_thread(re.sub, r'document\.currentScript\.remove\(\);?', '', code)
        #                 code = await asyncio.to_thread(re.sub, r'/\*\s*\$tsr-stream-boundary\s*\*/', '', code)
        #                 code = await asyncio.to_thread(re.sub, r'document\.dispatchEvent\(new Event\("x-web:bootstrap-data"\)\);?', '', code)
        #                 code = code.strip()
        #                 if len(code) > 50:
        #                     tsr_scripts.append(code)
        #         process = await asyncio.subprocess.create_subprocess_exec("node", *[os.path.join(base, "extractJson.js")], stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
        #         stdout, stderr = await process.communicate(("\n".join(tsr_scripts)).encode())
        #         if (process.returncode != 0):
        #             raise Exception("Errored in extracting json from source")
        #         jsonResponse = await asyncio.to_thread(json.loads, stdout)
        #         async with aiofiles.open("newjson.json", "wb") as f1:
        #             await f1.write(stdout)
        #         if (jsonResponse['matches'][1]['s'] != "success"):
        #             raise Exception(f"Errored when fetching post: {jsonResponse['matches'][1]['s']}")
        #         if (jsonResponse['matches'][1].get('l', {}).get('metadata', {}).get('status', '') == 'unavailable'):
        #             raise Exception(f"Errored when fetching post: {jsonResponse['matches'][1]['l']['metadata']['text']}")
        #         result = self.serovalParse(jsonResponse)
        #         if result.get('error'):
        #             return result
        #         result['medias'] = await self._parse_media(result['medias'])
        #         if result.get("quoted") is not None and result['quoted'].get("author") is None and result['quoted'].get("link") is not None:
        #             result['quoted'] = await self.download(result['quoted']['link'], max_size, return_media_url, video_format, caption_videos)
        #         if result.get("quoted") is not None and len(result.get("quoted").get("medias", [])) > 0:
        #             result['quoted']['medias'] = await self._parse_media(result['quoted']['medias'])
        #         if result.get("replying_to") is not None:
        #             try:
        #                 result['replying_to'] = await self.download(result['replying_to']['link'], max_size, return_media_url, video_format, caption_videos)
        #             except Exception as e:
        #                 traceback.print_exc()
        #                 result['replying_to']['error'] = str(e)
        #     else:
        #         raw = raw.group(1) + '}'
        #         rawResponse = await asyncio.to_thread(json.loads, raw.replace("&#x3D;", "="))
        #         result = self.rawParse(rawResponse)
        #         if result.get("medias"):
        #             result['medias'] = await self._parse_media(result['medias'])
        #         if result.get("quoted") is not None:
        #             try:
        #                 result['quoted'] = await self.download(result['quoted']['link'], max_size, return_media_url, video_format, caption_videos)
        #             except Exception as e:
        #                 result['quoted']['error'] = str(e)
        #     if result.get("replying_to") is not None:
        #         try:
        #             result['replying_to'] = await self.download(result['replying_to']['link'], max_size, return_media_url, video_format, caption_videos)
        #         except Exception as e:
        #             traceback.print_exc()
        #             result['replying_to']['error'] = str(e)

        self.result = result
        if return_media_url:
            return result
        self.filenames = []
        for idx, media in enumerate(result['medias']):
            if media['type'] == 'video' or media['type'] == 'animated_gif':
                videos = media['variants'][video_format]
                if not videos:
                    raise Exception(f"Couldn't get media with that video format, check if nsfw?")
                self.subtitles = media['variants']['dash'][0]['subtitle'] if not self.result.get('nsfw') and media['variants'].get('dash') else None
                downloaded = False
                for video in videos:
                    if (not video.get('size')) or (max_size and video['size'] <= max_size*1024*1024) or (not max_size) :
                        filename = f"{self.result.get('author')['username']}-{int(datetime.now().timestamp())}-{idx}"
                        filename = await self._downloader(video if video_format == 'dash' else video['url'], filename, 'video_dash' if video_format == 'dash' else 'video_direct', caption=caption_videos)
                        self.filenames.append(filename)
                        downloaded = True
                        break
                if not downloaded:
                    print(f"Couldn't download {idx}{'st' if idx == 0 else 'nd' if idx == 1 else 'rd' if idx == 2 else 'th'} file, every format is too large")
            else:
                filename = f"{self.result.get('author')['username']}-{int(datetime.now().timestamp())}-{idx}"
                filename = await self._downloader(media['url'], filename, type="photo")
                self.filenames.append(filename)
        self.result['filenames'] = self.filenames
        return self.result
    async def _fetch_subs(self, url):
        async with self.session.get(url) as r:
            rtext = await r.text()
            match = re.search(r"#EXTINF:\d+\.\d+,\n(.*?)\.(.*?)\n", rtext)
            ext = match.group(2)
            subtitle = match.group(1)
        sub = f"{self.result.get('author')['username']}-{int(datetime.now().timestamp())}.{ext}"
        with open(sub, 'wb') as f1:
            async with self.session.get(self.base_url + subtitle + '.' + ext) as r:
                while True:
                    chunk = await r.content.read(1024)
                    if not chunk:
                        break
                    f1.write(chunk)
        return sub
    async def _downloader(self, url: str|dict, filename: str, type: Literal['video_dash', 'video_direct', 'photo'], caption: bool = False):
        if type == "video_direct" or type == "photo":
            async with self.session.get(url) as r:
                progress = tqdm(total=int(r.headers.get('content-length', '0')), unit='iB', unit_scale=True)
                ext = mimetypes.guess_extension(r.headers.get('content-type'))
                with open(filename + ext, 'wb') as f1:
                    while True:
                        chunk = await r.content.read(1024)
                        if not chunk:
                            break
                        f1.write(chunk)
                        progress.update(len(chunk))
                progress.close()
            if type == 'video_direct' and self.subtitles and not self.no_ffmpeg:
                temp = os.path.splitext(filename+ext)[0] + "temp" + ext
                os.rename(filename + ext, temp)
                sub = await self._fetch_subs(self.subtitles)
                command = ['-i', temp, ]
                if caption:
                    command += [ "-vf", f"subtitles={sub}"]
                else:
                    command += ['-i', sub,'-c', 'copy', "-c:s", "mov_text"]
                command += ["-y", filename + ext]
                process = await asyncio.create_subprocess_exec("ffmpeg", *command)
                await process.wait()
                os.remove(sub)
                os.remove(temp)
            return filename + ext
        elif type == 'video_dash':
            temp_files = []
            subtitle = url.get('subtitle')
            audio = url.get('audio')
            link = url.get('url')
            vid_ext = 'mp4' if 'avc1' in url.get('codecs') else 'mov'
            vid = f"{self.result.get('author')['username']}-{int(datetime.now().timestamp())}-temp.{vid_ext}"
            await self._manifest_downloader(link, vid, vid_ext)
            temp_files.append(vid)
            ext = 'm4a' if 'mp4a' in url.get('codecs') else 'mp3'
            aud = f"{self.result.get('author')['username']}-{int(datetime.now().timestamp())}.{ext}"
            await self._manifest_downloader(audio, aud, ext)
            temp_files.append(aud)
            if subtitle:
                sub = await self._fetch_subs(subtitle)
                temp_files.append(sub)
            command = ["-i", vid, "-i", aud,  "-c", "copy", ]
            if subtitle:
                if caption:
                    command += ["-vf", f"subtitles={sub}"]
                else:
                    command += ["-i", sub, "-c:s", "mov_text"]
            command += ["-y", filename + '.' + vid_ext]
            process = await asyncio.create_subprocess_exec("ffmpeg", *command)
            await process.wait()
            [os.remove(file) for file in temp_files]
            return filename + '.' + vid_ext

    async def _manifest_downloader(self, url: str, filename: str, ext: str):
        async with self.session.get(url) as r:
            rtext = await r.text()
        start_pattern = r"MAP:URI=\"(.*?)\.(.*?)\""
        rest_pattern = r"#EXTINF:\d+\.\d+,\n(.*?)\n"
        matches = re.search(start_pattern, rtext)
        link = matches.group(1)
        ext = matches.group(2) if matches.group(2) != ext else ext
        link = self.base_url + link + "." + ext
        with open(filename, 'wb') as f1:
            async with self.session.get(link) as r:
                while True:
                    chunk = await r.content.read(1024)
                    if not chunk:
                        break
                    f1.write(chunk)
            urls = re.findall(rest_pattern, rtext)
            for i in urls:
                async with self.session.get(self.base_url + i) as r:
                    while True:
                        chunk = await r.content.read(1024)
                        if not chunk:
                            break
                        f1.write(chunk)
    async def _parse_seroval_videos(self, media: dict):
        subtitles_pattern = r"\#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID=\"(.*?)\",NAME=\"(.*?)\",(?:.*?)URI=\"(.*?)\""
        audios_pattern = r"#EXT-X-MEDIA:NAME=\"Audio\",TYPE=AUDIO,GROUP-ID=\"(.*?)\",AUTOSELECT=YES,URI=\"(.*?)\""
        videos_pattern = r"#EXT-X-STREAM-INF:AVERAGE-BANDWIDTH=(?:\d+),BANDWIDTH=(\d+),RESOLUTION=(\d+)x(\d+),CODECS=\"(.*?)\",(?:SUBTITLES=\"(.*?)\",)?AUDIO=\"(.*?)\"\n(.*?)\n"
        for i in range(len(media)):
            result = {}
            if (media[i]['type'] in ['video', 'animated_gif']):
                result['type'] = media[i]['type']
                result['thumbnail'] = media[i]['thumbnail']
                result['variants'] = {
                    "direct": [],
                    "dash": [],
                }
                if media[i]['type'] == 'video':
                    duration = media[i]['duration_millis']/1000
                    for j in media[i]['variants']:
                        if j['content_type'] == 'application/x-mpegURL':
                            async with self.session.get(j["url"], ) as r:
                                rtext = await r.text()
                            subtitles_match = re.findall(subtitles_pattern, rtext)
                            subtitles = []
                            for group_id, name, url in subtitles_match:
                                subtitles.append({"id": group_id, "name": name, "url": self.base_url + url})
                            audios_match = re.findall(audios_pattern, rtext)
                            audios = []
                            for group_id, url in audios_match:
                                audios.append({"id": group_id, "url": self.base_url + url})
                            videos_match = re.findall(videos_pattern, rtext)
                            videos = []
                            for bitrate, width, height, codecs, subtitle, audio, url in videos_match:
                                for sb in subtitles:
                                    if sb['id'] == subtitle:
                                        subtitle = sb['url']
                                        break
                                for ad in audios:
                                    if ad['id'] == audio:
                                        audio = ad['url']
                                        break
                                videos.append({"bitrate": int(bitrate), "height": height, "width": width, "codecs": codecs, "subtitle": subtitle, "audio": audio, "url": self.base_url + url, "size": int(((int(bitrate)*duration)/8)*0.9), "size_mb": round((((int(bitrate)*duration)/8)*0.9)/(1024*1024), 3), "type": "dash"})
                            result['variants']["dash"] += videos
                        else:
                            match = re.search(r"https://video\.twimg\.com/(?:ext_tw_video|amplify_video)/(?:.*?)vid/(?:.*?)/?(\d+)x(\d+)/", j['url'])
                            result['variants']["direct"].append({"bitrate": int(j['bitrate']), "url": j['url'], "height": match.group(2), "width": match.group(1), "size": int((((int(j['bitrate']))*duration)/8)*0.9), "size_mb": round((((int(j['bitrate']))*duration)/8)*0.9/(1024*1024), 3), "type": "direct"})
                    result['variants'] = {"direct": list(sorted(result['variants']['direct'], key=lambda x: x.get('size'), reverse=True)), "dash": list(sorted(result['variants']['dash'], key=lambda x: x.get('size'), reverse=True))}
                else:
                    for j in media[i]['variants']:
                        result['variants']["direct"].append({"bitrate": int(j['bitrate']), "url": j['url'], "height": media[i]['height'], "width": media[i]['width'], "size": None, "size_mb": None, "type": "direct"})
                media[i] = result
    async def _parse_media(self, media: dict):
        medias = []
        
        subtitles_pattern = r"\#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID=\"(.*?)\",NAME=\"(.*?)\",(?:.*?)URI=\"(.*?)\""
        audios_pattern = r"#EXT-X-MEDIA:NAME=\"Audio\",TYPE=AUDIO,GROUP-ID=\"(.*?)\",AUTOSELECT=YES,URI=\"(.*?)\""
        videos_pattern = r"#EXT-X-STREAM-INF:AVERAGE-BANDWIDTH=(?:\d+),BANDWIDTH=(\d+),RESOLUTION=(\d+)x(\d+),CODECS=\"(.*?)\",(?:SUBTITLES=\"(.*?)\",)?AUDIO=\"(.*?)\"\n(.*?)\n"
        for i in media:
            mdia = {}
            if i['type'] == 'video' or i['type'] == 'animated_gif':
                mdia['type'] = i['type']
                mdia['thumbnail'] = i['media_url_https']
                mdia['variants'] = {"direct": [], "dash": []}
                if i['type'] == 'video':
                    duration = i['video_info']['duration_millis']/1000
                    for j in i['video_info']['variants']:
                        if j['content_type'] == 'application/x-mpegURL':
                            try:
                                async with self.session.get(j["url"], ) as r:
                                    rtext = await r.text()
                            except Exception as e:
                                print(e, j['url'])
                                continue
                            subtitles_match = re.findall(subtitles_pattern, rtext)
                            subtitles = []
                            for group_id, name, url in subtitles_match:
                                subtitles.append({"id": group_id, "name": name, "url": self.base_url + url})
                            audios_match = re.findall(audios_pattern, rtext)
                            audios = []
                            for group_id, url in audios_match:
                                audios.append({"id": group_id, "url": self.base_url + url})
                            videos_match = re.findall(videos_pattern, rtext)
                            videos = []
                            for bitrate, width, height, codecs, subtitle, audio, url in videos_match:
                                for sb in subtitles:
                                    if sb['id'] == subtitle:
                                        subtitle = sb['url']
                                        break
                                for ad in audios:
                                    if ad['id'] == audio:
                                        audio = ad['url']
                                        break
                                videos.append({"bitrate": int(bitrate), "height": height, "width": width, "codecs": codecs, "subtitle": subtitle, "audio": audio, "url": self.base_url + url, "size": int(((int(bitrate)*duration)/8)*0.9), "size_mb": round((((int(bitrate)*duration)/8)*0.9)/(1024*1024), 3), "type": "dash"})
                            mdia['variants']["dash"] += videos
                        else:
                            match = re.search(r"https://video\.twimg\.com/(?:ext_tw_video|amplify_video)/(?:.*?)vid/(?:.*?)/?(\d+)x(\d+)/", j['url'])
                            mdia['variants']["direct"].append({"bitrate": int(j['bitrate']), "url": j['url'], "height": match.group(2), "width": match.group(1), "size": int((((int(j['bitrate']))*duration)/8)*0.9), "size_mb": round((((int(j['bitrate']))*duration)/8)*0.9/(1024*1024), 3), "type": "direct"})
                    mdia['variants'] = {"direct": list(sorted(mdia['variants']['direct'], key=lambda x: x.get('size'), reverse=True)), "dash": list(sorted(mdia['variants']['dash'], key=lambda x: x.get('size'), reverse=True))}
                else:
                    for j in i['video_info']['variants']:
                        mdia['variants']["direct"].append({"bitrate": int(j['bitrate']), "url": j['url'], "height": i.get('sizes', {}).get('large', {}).get('h'), "width": i.get('sizes', {}).get('large', {}).get('w'), "size": None, "size_mb": None, "type": "direct"})
            elif i['type'] == 'photo':
                mdia['type'] = i['type']
                mdia['url'] = i['media_url_https']
                mdia['height'] = i['original_info']['height']
                mdia['width'] = i['original_info']['width']
            medias.append(mdia)
        return medias
    async def _get_unauthenticated_tweet(self):
        cookies = {
            "gt": await self._get_guest_token()
        }
        headers = {
            'accept': '*/*',
            'accept-language': 'en-US,en;q=0.7',
            'authorization': self.bearer,
            'content-type': 'application/json',
            'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'x-guest-token': cookies['gt'],
        }
        params = {
            'variables': '{"cursor":null,"focalTweetId":%s,"rankingMode":null,"referrer":null,"ruxContext":null,"withFocalTweet":true,"withRuxInjections":null,"__relay_internal__pv__xclientsfeaturesappviewerisloggedinrelayprovider":false,"__relay_internal__pv__xclientsfeaturestweetcomponentssupplementaryframeenabledrelayprovider":false,"__relay_internal__pv__replydownvoteenabledrelayprovider":false,"__relay_internal__pv__xclientsfeaturestweetcomponentspostctapostctafetchenabledrelayprovider":true,"__relay_internal__pv__xclientsfeaturestweetcomponentsgrokanalyzepostrelayprovider":true,"__relay_internal__pv__xclientsfeaturestranslationgroktranslatedpostenabledrelayprovider":true,"__relay_internal__pv__xclientsfeaturestranslationnoteautotranslationenabledrelayprovider":true,"__relay_internal__pv__brandpartnerlabelenabledrelayprovider":false,"__relay_internal__pv__brandpartnerreviewenabledrelayprovider":false,"__relay_internal__pv__xclientsfeaturestweetcomponentsmediavideochaptersfetchenabledrelayprovider":false,"__relay_internal__pv__composerv2enabledrelayprovider":false,"__relay_internal__pv__xclientsfeaturestweetliveeventpostcontextliveeventpostcontextenabledrelayprovider":true,"__relay_internal__pv__xclientsfeaturestweetsportspostcontextenabledrelayprovider":true,"__relay_internal__pv__timelineuserbioautotranslationrelayprovider":true}' % self.tweet_id,
        }
        async with self.session.get(self.tweetdetail, headers=headers, params=params, cookies=cookies,) as r:
            result = await r.json()
            if self.debug:
                with open(os.path.join(base, "response.json"), "w") as f1:
                    json.dump(result, f1, indent=4)
        if not result.get('data'):
            raise Exception(f"Fetching data errored!: {result['errors'][0]['message']}")
        instructions = self.find(result, "instructions")
        tweet_results = None
        for instruction in instructions:
            if instruction.get("entries") is None:
                continue
            for entry in instruction['entries']:
                attempt = self.find(entry, "tweet_results")
                if attempt['rest_id'] == self.tweet_id:
                    tweet_results = attempt.get('result')
                    break
            if tweet_results:
                break
        if tweet_results is None:
            return {
                "error": "Post not available, reason not given"
            }
        return await self._tweet_result_parser(tweet_results)
    async def _get_authenticated_tweet(self):
        
        cookies = {
            'guest_id': self.guest_id,
            'auth_token': self.auth_token,
            'ct0': self.csrf,
        }
        headers = {
            'accept': '*/*',
            'accept-language': 'en-US,en;q=0.9',
            'authorization': self.bearer,
            'content-type': 'application/json',
            'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'x-twitter-active-user': 'yes',
            'x-csrf-token': self.csrf,
        }
        params = {
            'variables': '{"cursor":null,"focalTweetId":%s,"rankingMode":null,"referrer":null,"ruxContext":null,"withFocalTweet":true,"withRuxInjections":null,"__relay_internal__pv__xclientsfeaturesappviewerisloggedinrelayprovider":false,"__relay_internal__pv__xclientsfeaturestweetcomponentssupplementaryframeenabledrelayprovider":false,"__relay_internal__pv__replydownvoteenabledrelayprovider":false,"__relay_internal__pv__xclientsfeaturestweetcomponentspostctapostctafetchenabledrelayprovider":true,"__relay_internal__pv__xclientsfeaturestweetcomponentsgrokanalyzepostrelayprovider":true,"__relay_internal__pv__xclientsfeaturestranslationgroktranslatedpostenabledrelayprovider":true,"__relay_internal__pv__xclientsfeaturestranslationnoteautotranslationenabledrelayprovider":true,"__relay_internal__pv__brandpartnerlabelenabledrelayprovider":false,"__relay_internal__pv__brandpartnerreviewenabledrelayprovider":false,"__relay_internal__pv__xclientsfeaturestweetcomponentsmediavideochaptersfetchenabledrelayprovider":false,"__relay_internal__pv__composerv2enabledrelayprovider":false,"__relay_internal__pv__xclientsfeaturestweetliveeventpostcontextliveeventpostcontextenabledrelayprovider":true,"__relay_internal__pv__xclientsfeaturestweetsportspostcontextenabledrelayprovider":true,"__relay_internal__pv__timelineuserbioautotranslationrelayprovider":true}' % self.tweet_id,
            'features': '{"rweb_video_screen_enabled":false,"rweb_cashtags_enabled":true,"responsive_web_jetfuel_supplementary_frame_enabled":false,"profile_label_improvements_pcf_label_in_post_enabled":true,"responsive_web_profile_redirect_enabled":true,"rweb_tipjar_consumption_enabled":false,"verified_phone_label_enabled":false,"creator_subscriptions_tweet_preview_api_enabled":true,"responsive_web_graphql_timeline_navigation_enabled":true,"premium_content_api_read_enabled":false,"communities_web_enable_tweet_community_results_fetch":true,"c9s_tweet_anatomy_moderator_badge_enabled":true,"responsive_web_grok_analyze_button_fetch_trends_enabled":false,"responsive_web_grok_analyze_post_followups_enabled":true,"rweb_cashtags_composer_attachment_enabled":true,"responsive_web_jetfuel_frame":true,"rweb_sports_post_context_enabled":true,"x_elections_post_context_enabled":true,"responsive_web_grok_share_attachment_enabled":true,"responsive_web_grok_annotations_enabled":true,"articles_preview_enabled":true,"responsive_web_edit_tweet_api_enabled":true,"rweb_conversational_replies_downvote_enabled":false,"graphql_is_translatable_rweb_tweet_is_translatable_enabled":true,"view_counts_everywhere_api_enabled":true,"longform_notetweets_consumption_enabled":true,"responsive_web_twitter_article_tweet_consumption_enabled":true,"content_disclosure_indicator_enabled":true,"content_disclosure_ai_generated_indicator_enabled":true,"responsive_web_grok_show_grok_translated_post":true,"responsive_web_grok_analysis_button_from_backend":true,"post_ctas_fetch_enabled":true,"freedom_of_speech_not_reach_fetch_enabled":true,"standardized_nudges_misinfo":true,"tweet_with_visibility_results_prefer_gql_limited_actions_policy_enabled":true,"longform_notetweets_rich_text_read_enabled":true,"longform_notetweets_inline_media_enabled":false,"responsive_web_nested_quote_preview_enabled":true,"responsive_web_grok_image_annotation_enabled":true,"responsive_web_grok_imagine_annotation_enabled":true,"responsive_web_made_on_x_label_enabled":false,"responsive_web_grok_community_note_auto_translation_is_enabled":true,"responsive_web_enhance_cards_enabled":false}',
            'fieldToggles': '{"withPayments":false,"withDmBlocks":false,"withArticleRichContentState":true,"withArticlePlainText":false,"withArticleSummaryText":true,"withArticleVoiceOver":true,"withGrokAnalyze":false,"withDisallowedReplyControls":false}',
        }
        async with self.session.get(self.tweetdetail, cookies=cookies, headers=headers, params=params, ) as r:
            result = await r.json()
            if self.debug:
                with open(os.path.join(base, "response.json"), "w") as f1:
                    json.dump(result, f1, indent=4)
        if not result.get('data'):
            raise Exception(f"Fetching data errored!: {result['errors'][0]['message']}")
        instructions = self.find(result, "instructions")
        tweet_results = None
        for instruction in instructions:
            if instruction.get("entries") is None:
                continue
            for entry in instruction['entries']:
                attempt = self.find(entry, "tweet_results")
                if attempt['rest_id'] == self.tweet_id:
                    tweet_results = attempt.get('result')
                    break
            if tweet_results:
                break
        if tweet_results is None:
            return {
                "error": "Post not available, reason not given"
            }
        if tweet_results.get("tweet"):
            tweet_results = tweet_results.get("tweet")
        return await self._tweet_result_parser(tweet_results)
    @staticmethod
    def find(obj: dict|list, searched_key: str):
        if isinstance(obj, dict):
            for key, value in obj.items():
                if key == searched_key:
                    return value
                else:
                    result = TwitterDownloader.find(value, searched_key)
                    if result:
                        return result
        elif isinstance(obj, list):
            for i in obj:
                result = TwitterDownloader.find(i, searched_key)
                if result:
                    return result
        return None
    async def _legacy_tweet_result_parser(self, tweet_results: dict) -> dict:
        info = {}
        attempt = self.find(tweet_results['legacy'], 'media')
        if attempt:
            info['medias'] = attempt
        else:
            info['medias'] = {}
        print(tweet_results['legacy'])
        info['medias'] = await self._parse_media(info['medias'])
        username = self.find(tweet_results, 'screen_name')
        info['author'] = {"username": "".join([x for x in username if x not in '\\/:*?"<>|()']),
                        "nick": self.find(tweet_results, 'name'),
                        "link": f'https://x.com/{username}',
                        "avatar": None}

        attempt = self.find(tweet_results, 'profile_image_url_https')
        if not attempt:
            info['author']['avatar'] = self.find(tweet_results, 'image_url')
        else:
            info['author']['avatar'] = attempt

        if note_tweet := tweet_results.get("note_tweet"):
            info["full_text"] = unescape(note_tweet['note_tweet_results']['result'].get("text"))
        else:
            info["full_text"] = unescape(tweet_results["legacy"]["full_text"])
        quoted = None
        if (quoted := tweet_results.get("quoted_status_result")) or tweet_results['legacy'].get("is_quote_status"):
            if not quoted:
                try:
                    info["quoted"] = await self.download(tweet_results['legacy'].get('quoted_status_permalink').get('expanded'), return_media_url=True)
                except:
                    info['quoted'] = {'link': tweet_results['legacy'].get('quoted_status_permalink').get('expanded')}
            else:

                info["quoted"] = {}
                if quoted['result'].get('legacy') is None:
                    info['quoted'] = {
                        'error': quoted['result'].get('__typename')
                    }
                else:
                    username = self.find(quoted, 'screen_name')
                    if quoted_media := quoted["result"]["legacy"]["entities"].get("media"):
                        info["quoted"]["medias"] = await self._parse_media(quoted_media)
                    info["quoted"]["full_text"] = unescape(quoted["result"]["legacy"].get('full_text'))
                    info["quoted"]['author'] = {"username": "".join([x for x in username if x not in '\\/:*?"<>|()']), 
                                                "nick": self.find(quoted, 'name'),
                                                "link": f'https://x.com/{username}',
                                                "avatar": None}
                    attempt = self.find(quoted, 'profile_image_url_https')
                    if attempt:
                        info['quoted']['author']['avatar'] = attempt
                    else:
                        info['quoted']['author']['avatar'] = self.find(quoted, 'image_url')
                    info["quoted"]['link'] = tweet_results['legacy'].get('quoted_status_permalink').get('expanded')
        elif reply := tweet_results['legacy'].get("in_reply_to_status_id_str"):
            try:
                info["replying_to"] = await self.download(f'https://x.com/{tweet_results["legacy"].get("in_reply_to_screen_name")}/status/{reply}', return_media_url=True, authenticated=True if hasattr(self, "csrf") else False)
            except Exception as e:
                info["replying_to"] = {"error": str(e)}
        info["link"] = f"https://x.com/{info['author']['username']}/status/{tweet_results['legacy']['id_str']}"
        info["date_posted"] = datetime.strptime(tweet_results['legacy'].get('created_at'), "%a %b %d %H:%M:%S %z %Y").timestamp()
        info["bookmarks"] = tweet_results['legacy'].get("bookmark_count", 0)
        info["likes"] = tweet_results['legacy'].get("favorite_count", 0)
        info["quotes"] = tweet_results['legacy'].get("quote_count", 0)
        info["replies"] = tweet_results['legacy'].get("reply_count", 0)
        info["retweets"] = tweet_results['legacy'].get("retweet_count", 0)
        info["views"] = tweet_results['views'].get('count', 0)
        if tweet_results.get("birdwatch_pivot"):
            note_url = tweet_results['birdwatch_pivot']['destinationUrl']

            if not hasattr(self, "fetchnote"):
                os.remove(os.path.join(base, "apiurls.json"))
                self.restid, self.tweetdetail, self.fetchnote = await self._get_api_url()
            params = {
                'variables': json.dumps({"note_id": note_url.split("/n/")[1]}),
                'features': json.dumps(FEATURES_BIRDWATCH),
            }
            cookies = {
                'guest_id': self.guest_id,
                'auth_token': self.auth_token,
                'ct0': self.csrf,
            }
            headers = {
                'accept': '*/*',
                'accept-language': 'en-US,en;q=0.7',
                'authorization': self.bearer,
                'content-type': 'application/json',
                'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                'x-csrf-token': self.csrf,
            }
            async with self.session.get(self.fetchnote, headers=headers, cookies=cookies, params=params) as r:
                result = await r.json()
            if not result.get('data'):
                if "following features cannot be null" in result['errors'][0]['message']:
                    new_features = result['errors'][0]['message'].split(': ')[1].split(', ')
                    for ft in new_features:
                        if self.debug:
                            print(f"adding new feature {ft} to features")
                        FEATURES_BIRDWATCH[ft] = True
                    with open(os.path.join(base, 'features_birdwatch.json'), 'w') as f1:
                        json.dump(FEATURES_BIRDWATCH, f1)
                    params = {
                        'variables': json.dumps({"note_id": note_url.split("/n/")[1]}),
                        'features': json.dumps(FEATURES_BIRDWATCH),
                    }

                    async with self.session.get(self.fetchnote, headers=self.headers, cookies=self.cookies, params=params) as r:
                        result = await r.json()
                birdwatch = result['data']['birdwatch_note_by_rest_id']['data_v1']
                birdwatch2 = result['data']['birdwatch_note_by_rest_id']
                info['added_context'] = {'url': note_url, 'text': birdwatch['summary']['text'], 
                                         'classification': birdwatch['classification'], 'trustworthy_sources': birdwatch['trustworthy_sources'], 
                                         'rating_status': birdwatch2['rating_status'], 'created_at': datetime.fromtimestamp(int(birdwatch2['created_at'])/1000).isoformat(),
                                         'context_author': {'alias': birdwatch2['birdwatch_profile']['alias'], 'successful_ratings_helpful_pct': round(birdwatch2['birdwatch_profile']['ratings_count']['successful']['helpful_count'] / birdwatch2['birdwatch_profile']['ratings_count']['successful']['total'], 2)},
                                         'authenticated_fetch': True}
            else:
                info['added_context'] = {'url': note_url, 'text': tweet_results['birdwatch_pivot']['subtitle']['text'], 'authenticated_fetch': False}
        if tweet_results['legacy'].get("possibly_sensitive"):
            info["nsfw"] = True
        return info
    async def _tweet_result_parser(self, tweet_results: dict) -> dict:
        if tweet_results.get("tombstone"):
            return {
                "error": tweet_results['tombstone']['text']['text']
            }
        info = {}
        info['medias'] = tweet_results.get('media_entities2', [])
        if info.get("medias"):
            info['medias'] = await self._parse_media(info['medias'])
        user_results = tweet_results['core']['user_results']['result']
        username = user_results['core']['screen_name']
        info['author'] = {"username": username,
                        "nick": user_results['core']['name'],
                        "link": f'https://x.com/{username}',
                        "avatar": user_results['avatar']['image_url'],
                        "location": user_results.get('location').get('location')}


        info["full_text"] = tweet_results['details']['full_text']
        quoted = None
        if quoted := tweet_results.get("quoted_tweet_results"):
            info["quoted"] = await self._tweet_result_parser(quoted['result'])
        elif reply := tweet_results.get("reply_to_results"):
            try:
                info["replying_to"] = await self.download(f'https://x.com/i/status/{reply['rest_id']}', return_media_url=True)
            except Exception as e:
                info["replying_to"] = {"error": str(e)}
        info["link"] = f"https://x.com/{info['author']['username']}/status/{tweet_results['rest_id']}"
        info["date_posted"] = tweet_results['details']['created_at_ms'] / 1000
        counts = tweet_results['counts']
        info["bookmarks"] = counts.get("bookmark_count")
        info["likes"] = counts.get("favorite_count", 0)
        info["quotes"] = counts.get("quote_count", 0)
        info["replies"] = counts.get("reply_count", 0)
        info["retweets"] = counts.get("retweet_count", 0)
        info["views"] = tweet_results['views'].get('count', 0)
        if tweet_results.get("birdwatch_pivot"):
            note_url = tweet_results['birdwatch_pivot']['destination_url']


            info['added_context'] = {'url': note_url, 'text': tweet_results['birdwatch_pivot']['note']['summary']['text'], 'authenticated_fetch': False}
        if tweet_results['legacy'].get("possibly_sensitive"):
            info["nsfw"] = True
        return info
    async def _get_guest_token(self):
        if os.path.exists(os.path.join(base, "guesttoken.txt")):
            with open(os.path.join(base, "guesttoken.txt"), "r") as f1:
                a = f1.read().split("\t")
                guesttoken = a[0]
                expiry = a[1]
                if datetime.fromisoformat(expiry)>datetime.now():
                    return guesttoken
        headers = {
            'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
            'accept-language': 'en-US,en;q=0.7',
            'priority': 'u=0, i',
            'sec-ch-ua': '"Chromium";v="136", "Brave";v="136", "Not.A/Brand";v="99"',
            'sec-ch-ua-mobile': '?0',
            'sec-ch-ua-platform': '"Windows"',
            'sec-fetch-dest': 'document',
            'sec-fetch-mode': 'navigate',
            'sec-fetch-site': 'none',
            'sec-fetch-user': '?1',
            'sec-gpc': '1',
            'upgrade-insecure-requests': '1',
            'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36',
        }
        bearer = await self._get_bearer_token()
        headers['authorization'] = self.bearer
        async with self.session.post("https://api.x.com/1.1/guest/activate.json", headers=headers) as r:
            guestToken = (await r.json()).get("guest_token")
        if guestToken is not None:
            with open(os.path.join(base, "guesttoken.txt"), "w") as f1:
                f1.write(f"{guestToken}\t{(datetime.now()+timedelta(days=7)).isoformat()}")
            return guestToken
    async def _get_api_url(self):
        
        pattern = r'(https://abs\.twimg\.com/x-web/x-web/assets/(?:.*?)\.js)'
        cookies = {}
        async with self.session.get(self.link, headers=self.headers, cookies=cookies) as r:
            text = await r.text('utf-8')

            matches = await asyncio.to_thread(re.findall, pattern, text)


        pattern2 = r'id:\s?\`(.*?)\`,\s?metadata:\s?\{\}.\s?name:\s?`TweetResultByRestId`'
        pattern3 = r'id:\s?\`(.*?)\`,\s?metadata:\s?\{\}.\s?name:\s?`TweetDetail`'
        restid = None
        tweetdetail = None
        for match in matches:
            async with self.session.get(match) as r:
                response = await r.text()
            if restid is None:
                restid =(await asyncio.to_thread(re.search, pattern2, response))
            if tweetdetail is None:
                tweetdetail = await asyncio.to_thread(re.search, pattern3, response)
            if restid and tweetdetail:
                break
        if restid is None or tweetdetail is None:
            raise Exception(f"Couldnt fetch api urls")
        restid = restid.group(1)
        tweetdetail = tweetdetail.group(1)
        restid = f'https://api.x.com/graphql/{restid}/TweetResultByRestId'
        tweetdetail = f'https://x.com/i/api/graphql/{tweetdetail}/TweetDetail'
        js_fetchnote = r"(\d+)\:\"((?:[^\"]*?)Birdwatch(?:[^\"]*?))\","
        js_fetchnote_match = await asyncio.to_thread(re.findall, js_fetchnote, text)
        fetchnote = None
        base_url = "https://abs.twimg.com/responsive-web/client-web/"
        for number, url in js_fetchnote_match:
            sett_pattern = fr"{number}:\"([\w\d]+)\","
            setting = await asyncio.to_thread(re.search, sett_pattern, text)
            async with self.session.get(base_url + url + '.' + setting.group(1) + "a" + ".js" ) as r:
                js_text = await r.text("utf-8")
                fetchnote_pattern = r":\"(.*?)\",operationName:\"BirdwatchFetchOneNote\",.*?}}"
                js_text = js_text.split("queryId")
                for i in js_text:
                    if fetchnote:=(await asyncio.to_thread(re.search, fetchnote_pattern, i)):
                        fetchnote = fetchnote.group(1)
                        break
            if fetchnote:
                break
        fetchnote_url = f"https://x.com/i/api/graphql/{fetchnote}/BirdwatchFetchOneNote"
        thejson = {"restid": restid, "tweetdetail": tweetdetail, "fetchnote": fetchnote_url}
        async with aiofiles.open(os.path.join(base, "apiurls.json"), "w") as f1:
            await f1.write(json.dumps(thejson))
        return restid, tweetdetail, fetchnote_url
    async def _get_bearer_token(self):
        if not hasattr(self, "bearer") or not isinstance(self.bearer, str):
            if os.path.exists(os.path.join(base, "bearer_token.txt")):
                with open(os.path.join(base, "bearer_token.txt"), "r") as f1:
                    self.bearer = f1.read()
                return self.bearer
            else:
                link = self.link if hasattr(self, "link") else "https://x.com"
                
                pattern = r"entryHref=\"(https://abs.twimg.com/x-web/x-web/entry-client-logged-out-(?:.*?)\.js)\""
                async with self.session.get(link, headers=self.headers) as r:
                    response = await r.text()
                entry_client_js = (await asyncio.to_thread(re.search, pattern, response)).group(1)

                async with self.session.get(entry_client_js) as r:
                    response = await r.text()
                pattern = r"/startup-.*?\.js"
                startup = (await asyncio.to_thread(re.findall, pattern, response))
                for start in startup:
                    bearer_url = f"https://abs.twimg.com/x-web/x-web/assets{start}"
                    async with self.session.get(bearer_url) as r:
                        response = await r.text()
                    pattern = r"`(Bearer .*?)`"
                    self.bearer = await asyncio.to_thread(re.search, pattern, response)
                    if self.bearer:
                        break
                if self.bearer is None:
                    raise Exception(f"Couldnt get bearer token")
                self.bearer = self.bearer.group(1)
                with open(os.path.join(base, "bearer_token.txt"), "w") as f1:
                    f1.write(self.bearer)
                return self.bearer
class Grok(TwitterDownloader):
    payloads = {
            "init": {
                    "event": {
                        "type": "session.create",
                        "event_id": f"evt_init_",
                        "session": {
                            "model": "fast",
                            "x_grok": {
                                "protocol_capabilities": [
                                    "conversation_attached",
                                    "custom_methods_v1",
                                    "workspace_servers_v1"
                                ],
                                "use_chunk": True,
                                "disable_artifact": True,
                                "accept_interleaved_phases": True,
                                "disabled_connector_ids": []
                            }
                        }
                    }
                },
            "resume": {
                "session_id": None,
                "event": {
                    "type": "session.create",
                    "event_id": "evt_init_",
                    "session": {
                        "model": "fast",
                        "x_grok": {
                            "protocol_capabilities": [
                                "conversation_attached",
                                "custom_methods_v1",
                                "workspace_servers_v1"
                            ],
                            "use_chunk": True,
                            "disable_artifact": True,
                            "accept_interleaved_phases":True,
                            "disabled_connector_ids": [],
                            "conversation_id": None,
                            "load_existing": True
                        }
                    }
                }
            },
            "create": {
                "session_id": None,
                "event": {
                    "type": "response.create",
                    "event_id": "evt_resp_",
                    "item": {
                        "type": "message",
                        "role": "user",
                        "content": [
                            {
                                "type": "input_text",
                                "text": None
                            }
                        ],
                        "x_grok": {
                            "client_message_id": None
                        }
                    }
                }
            },
            "ping": {
                "event": {
                    "type": "ping",
                    "event_id": "evt_hb_"
                }
            }
        }
    class missing_credentials(Exception):
        def __init__(self, *args):
            super().__init__(*args)
    def __init__(self, **kwargs):
        if kwargs.get("credentials") is None:
            raise self.missing_credentials(f"Missing credentials from initialization")
        super().__init__(**kwargs)
        self.headers = {
            'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/jxl,image/avif,image/webp,image/apng,*/*;q=0.8',
            'accept-language': 'en-US,en;q=0.7',
            'cache-control': 'max-age=0',
            'priority': 'u=0, i',
            'sec-ch-ua': '"Chromium";v="158", "Not.A/Brand";v="24", "Brave";v="158"',
            'sec-ch-ua-mobile': '?0',
            'sec-ch-ua-platform': '"Windows"',
            'sec-fetch-dest': 'document',
            'sec-fetch-mode': 'navigate',
            'sec-fetch-site': 'same-origin',
            'sec-fetch-user': '?1',
            'sec-gpc': '1',
            'upgrade-insecure-requests': '1',
            'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36',
        }
        self.tasks: set[asyncio.Task] = set()
        self.last_response_id = None
    async def __aenter__(self):
        if self.session is None:
            self.session = aiohttp.ClientSession(
                connector=self._give_connector(self.proxy), max_field_size=MAX_FIELD_SIZE
            )
            self.close_session = True
        return self
    async def __aexit__(self, exc_type, exc, tb):
        for i in self.tasks:
            i.cancel()
        if hasattr(self, "connection"):
            if self.connection.closed == False:
                await self.connection.close()
        if self.close_session:
            await self.session.close()
        
    class Cant_Find_JWT(Exception):
        def __init__(self, *args):
            super().__init__(*args)
    class CloudflareBlock(Exception):
        def __init__(self, *args):
            super().__init__(*args)
    async def _get_api_urls(self, fresh: bool = False):
        api_urls_path = os.path.join(base, "apiurls.json")
        if os.path.exists(
            api_urls_path
        ) and fresh != True:
            async with aiofiles.open(
                api_urls_path, "r"
            ) as f1:
                apiurls = await f1.read()
                apiurls = json.loads(apiurls)
            if apiurls.get("grok_account_jwt"):
                return apiurls
        elif os.path.exists(api_urls_path):
            async with aiofiles.open(
                api_urls_path, "r"
            ) as f1:
                apiurls = await f1.read()
                apiurls = json.loads(apiurls)
        else:
            apiurls = {}
        entry_href_pattern = r"entryHref=\"(https://(?:[^\"]*?))\""
        async with self.session.get("https://x.com/i/grok", headers=self.headers, cookies=self.cookies) as r:
            response = await r.text()
        entry_url = await asyncio.to_thread(re.search, entry_href_pattern, response)
        grok_jwt = None
        if "cloudflare" in response and entry_url is None:
            logging.debug(f"Getting API Urls with legacy method")
            js_pattern = r"(\d+):\"((?:[^\"]*?)GrokAccountLink(?:[^\"]*?))\""
            grok_jwt_pattern = r"\{id:\"([^\"]*?)\",metadata:\{\},name:\"grokAccountJwtQuery\""
            js_match = await asyncio.to_thread(re.findall, js_pattern, response)
            logger.debug(f"Found {len(js_match)} potential js files with jwt query")
            for number, link in js_match:
                js_code = await asyncio.to_thread(re.search, str(number) + r":\"([^\"\.]*?)\"", response)
                js_link = f"https://abs.twimg.com/responsive-web/client-web/{link}.{js_code.group(1)}a.js"
                logger.debug(f"Checking {js_link}")
                async with self.session.get(js_link) as r:
                    resp = await r.text()
                grok_jwt = await asyncio.to_thread(re.search, grok_jwt_pattern, resp)
                if grok_jwt:
                    logger.debug(f"Found jwt query in {js_link}")
                    break
        else:
            logger.debug(f"Entry url: {entry_url.group(1)}")
            async with self.session.get(entry_url.group(1), headers={
                'Origin': 'https://x.com',
                'sec-ch-ua-platform': '"Windows"',
                'Referer': 'https://x.com/',
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36',
                'sec-ch-ua': '"Chromium";v="158", "Not.A/Brand";v="24", "Brave";v="158"',
                'sec-ch-ua-mobile': '?0',
            }) as r:
                js_response = await r.text()
            assets_pattern = r"\"(assets/(?:[^\"]*?).js)\""
            assets_urls = await asyncio.to_thread(re.findall, assets_pattern, js_response)
            grok_jwt_pattern = r"params:\{id:\`([^\`]*?)\`,(?:[^\`]*?)name:\`grokAccountJwtQuery\`"
            logger.debug(f"found {len(assets_urls)} asset urls, searching for grokAccountJwtQuery")
            for asset_url in assets_urls:
                logger.debug(f"Checking {'https://abs.twimg.com/x-web/x-web/' + asset_url}")
                async with self.session.get("https://abs.twimg.com/x-web/x-web/" + asset_url, headers={
                    'Origin': 'https://x.com',
                    'sec-ch-ua-platform': '"Windows"',
                    'Referer': 'https://x.com/',
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36',
                    'sec-ch-ua': '"Chromium";v="158", "Not.A/Brand";v="24", "Brave";v="158"',
                    'sec-ch-ua-mobile': '?0',
                }) as r:
                    asset_response = await r.text()
                grok_jwt = await asyncio.to_thread(re.search, grok_jwt_pattern, asset_response)
                if grok_jwt:
                    logger.debug(f"Found in {asset_url}")
                    break
        if grok_jwt is None:
            raise self.Cant_Find_JWT(f"Failed to find grokAccountJwtQuery")
        grok_jwt = grok_jwt.group(1)
        apiurls['grok_account_jwt'] = f"https://api.x.com/graphql/{grok_jwt}/grokAccountJwtQuery"
        async with aiofiles.open(api_urls_path, "w") as f1:
            await f1.write(json.dumps(apiurls))
        logger.debug(f"Updated grok account jwt url")
        return apiurls
    class token_userid_error(Exception):
        def __init__(self, *args):
            super().__init__(*args)
    async def _get_token_and_userid(self, fresh: bool = False):

        token_userid_path = os.path.join(base, "token_userid.json")
        if os.path.exists(token_userid_path) and fresh != True:
            async with aiofiles.open(token_userid_path, "r") as f1:
                token_userid = json.loads(await f1.read())
            if datetime.now() < datetime.fromisoformat(token_userid['token_expiry']):
                logger.debug("JWT token still valid")
                return token_userid
            logger.debug("token expired, getting a new one")
        await self._get_bearer_token()
        apiurls = await self._get_api_urls()
        grok_account_jwt = apiurls.get("grok_account_jwt")
        headers = {
            'accept': '*/*',
            'accept-language': 'en-US,en;q=0.7',
            'authorization': self.bearer,
            'content-type': 'application/json',
            'origin': 'https://x.com',
            'priority': 'u=1, i',
            'referer': 'https://x.com/',
            'sec-ch-ua': '"Chromium";v="158", "Not.A/Brand";v="24", "Brave";v="158"',
            'sec-ch-ua-mobile': '?0',
            'sec-ch-ua-platform': '"Windows"',
            'sec-fetch-dest': 'empty',
            'sec-fetch-mode': 'cors',
            'sec-fetch-site': 'same-site',
            'sec-gpc': '1',
            'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36',
            'x-csrf-token': self.csrf,
            'x-twitter-active-user': 'yes',
        }
        params = {
            'variables': "{}"
        }
        async with self.session.get(grok_account_jwt, headers=headers, cookies=self.cookies, params=params) as r:
            logger.debug(f"Asking for auth to {r.url}")
            logger.debug(f"Result: {await r.text()}")
            response = await r.json()
        if response.get("data", {}).get("grok_account_jwt", {}).get("status") != "OK":
            raise self.token_userid_error(f"Errored when fetching jwt token and userid: \n{response}")
        import base64
        payload = response.get("data", {}).get("grok_account_jwt", {}).get("token").split(".")[1]
        payload =  json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        token_userid = {
            "token": response.get("data", {}).get("grok_account_jwt", {}).get("token"),
            "grok_user_id": response.get("data", {}).get("grok_account_jwt", {}).get("grok_user_id"),
            "token_expiry": datetime.fromtimestamp(int(payload['exp'])).isoformat(),
                
        }
        logger.debug(f"Updated token, new token expires in: {(datetime.fromtimestamp(int(payload['exp'])) - datetime.now()).total_seconds() / (60*60*60) :.4f} hours")
        async with aiofiles.open(token_userid_path, "w") as f1:
            await f1.write(json.dumps(token_userid))
        return token_userid
    async def ping_worker(self):
        payload = deepcopy(self.payloads.get("ping"))
        while True:
            await asyncio.sleep(1)
            payload['event']['event_id'] = "evt_hb_" + str(int(datetime.now().timestamp() * 1000))
            logger.debug(f"Sending ping")
            await self.connection.send_json(payload)
    async def start_chat(self):
        self.token_userid = await self._get_token_and_userid()
        headers = {
            'Upgrade': 'websocket',
            'Origin': 'https://x.com',
            'Cache-Control': 'no-cache',
            'Accept-Language': 'en-US,en;q=0.9',
            'Pragma': 'no-cache',
            'Connection': 'Upgrade',
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36',
        }
        params = {
            'uid': self.token_userid.get("grok_user_id"),
        }
        self.connection: aiohttp.ClientWebSocketResponse = await self.session.ws_connect('wss://grok.com/ws/mgw/', headers=headers, params=params, protocols=[
                f"xai-x-user.{self.token_userid.get('token')}"
            ], compress=15) 
        event_id = uuid.uuid4()
        payload = deepcopy(self.payloads['init'])
        payload['event']['event_id'] += str(event_id)
        logger.debug(f"Sending init payload")
        await self.connection.send_json(payload)
        while True:
            msg = await self.connection.receive_json()
            logger.debug(f"Received message: {msg}")
            if msg.get("event", {}).get('type') == 'session.created':
                self.info = {
                    'session_id': msg.get("session_id")
                }
                break
        self.tasks.add(asyncio.create_task(self.ping_worker()))
        return self.info['session_id']
    async def resume_chat(self, session_id: str, last_response_id: str):
        self.token_userid = await self._get_token_and_userid()
        headers = {
            'Upgrade': 'websocket',
            'Origin': 'https://x.com',
            'Cache-Control': 'no-cache',
            'Accept-Language': 'en-US,en;q=0.9',
            'Pragma': 'no-cache',
            'Connection': 'Upgrade',
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36',
        }
        params = {
            'uid': self.token_userid.get("grok_user_id"),
        }
        self.connection: aiohttp.ClientWebSocketResponse = await self.session.ws_connect('wss://grok.com/ws/mgw/', headers=headers, params=params, protocols=[
                f"xai-x-user.{self.token_userid.get('token')}"
            ], compress=15) 
        event_id = uuid.uuid4()
        payload = deepcopy(self.payloads['resume'])
        payload['event']['event_id'] += str(event_id)
        payload['session_id'] = session_id
        payload['event']['session']['x_grok']['conversation_id'] = session_id
        logger.debug(f"Sending resume payload")
        await self.connection.send_json(payload)
        while True:
            msg = await self.connection.receive_json()
            logger.debug(f"Received message: {msg}")
            if msg.get("event", {}).get('type') == 'session.created':
                self.info = {
                    'session_id': msg.get("session_id")
                }
                break
        self.tasks.add(asyncio.create_task(self.ping_worker()))
        self.last_response_id = last_response_id
        return self.info['session_id']
    async def upload_file(self, file: str):
        self.token_userid = await self._get_token_and_userid()
        headers = {
            'accept': 'application/json',
            'accept-language': 'en-US,en;q=0.7',
            'authorization': f"Bearer {self.token_userid['token']}",
            'content-type': 'application/json',
            'origin': 'https://x.com',
            'priority': 'u=1, i',
            'referer': 'https://x.com/',
            'sec-ch-ua': '"Chromium";v="158", "Not.A/Brand";v="24", "Brave";v="158"',
            'sec-ch-ua-mobile': '?0',
            'sec-ch-ua-platform': '"Windows"',
            'sec-fetch-dest': 'empty',
            'sec-fetch-mode': 'cors',
            'sec-fetch-site': 'cross-site',
            'sec-gpc': '1',
            'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36',
            'x-xai-request-id': str(uuid.uuid4()),
            'x-xai-token-auth': 'x-user',
        }
        json_data = {
            'fileName': file,
            'fileMimeType': (mimetypes.guess_type(file))[0],
            'sizeBytes': str(os.path.getsize(file)),
            'resumableSupported': False,
            'multipartSupported': False,
        }
        upload_url = "https://grok.com/rest/app-chat/upload-file-v2/init"
        logger.debug(f"Uploading to {upload_url} with data: {json_data}")
        async with self.session.post(upload_url, headers=headers, json=json_data) as r:
            response = await r.json()
        headers = {
            'accept': '*/*',
            'accept-language': 'en-US,en;q=0.7',
            'origin': 'https://x.com',
            'priority': 'u=1, i',
            'referer': 'https://x.com/',
            'sec-ch-ua': '"Chromium";v="158", "Not.A/Brand";v="24", "Brave";v="158"',
            'sec-ch-ua-mobile': '?0',
            'sec-ch-ua-platform': '"Windows"',
            'sec-fetch-dest': 'empty',
            'sec-fetch-mode': 'cors',
            'sec-fetch-site': 'cross-site',
            'sec-gpc': '1',
            'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36',
        }
        headers.update(
            response.get("singlePut").get("requiredHeaders")
        )
        url = response.get("singlePut").get("url")
        data = b""
        async with aiofiles.open(file, "rb") as f1:
            data = await f1.read()
        async with self.session.put(url, headers=headers, data=data) as r:
            logger.debug(f"Upload status: {r.status}")
        return response
    def get_last_response_id(self):
        return self.last_response_id
    def get_session_id(self):
        return self.info.get('session_id')
    async def add_response(self, query: str, files: list[str] = None):
        if hasattr(self, "connection") is False:
            raise ConnectionError(f"You haven't connected yet. use Grok.start_connection() or Grok.resume_connection() function")
        if self.connection.closed:
            raise ConnectionAbortedError(f"Connection is closed")
        if datetime.fromisoformat(self.token_userid.get("token_expiry")) < datetime.now():
            logger.debug(f"Token expired, getting new one.")
            await self.close_connection()
            self.token_userid = await self._get_token_and_userid()
            logger.debug(f"Attempting to resume chat")
            await self.resume_chat(self.info.get("session_id"))
        payload = deepcopy(self.payloads.get("create"))
        payload['session_id'] = self.info['session_id']
        payload['event']['event_id'] += str(uuid.uuid4())
        payload['event']['item']['content'][0]['text'] = query
        payload['event']['item']['x_grok']['client_message_id'] = str(uuid.uuid4())
        if self.last_response_id:
            payload['event']['parent_response_id'] = self.last_response_id
        self.last_response_id = payload['event']['item']['x_grok']['client_message_id']
        if files:
            payload['event']['file_attachment_ids'] = []
            for file in files:
                file_response = await self.upload_file(file)
                payload['event']['file_attachment_ids'].append(file_response.get("assetId"))
        logger.debug(f"Sending create payload")
        await self.connection.send_json(payload)
        response = ""
        images = []
        error_message = ""
        async for msg in self.connection:
            msg = msg.json()
            logger.debug(f"Received message: {msg}")
            event = msg.get("event", {})
            chunk = event.get("chunk", {})
            if chunk.get("text", {}).get("channel") == "CHANNEL_ASSISTANT_RESPONSE":
                response += chunk.get("text", {}).get("text", "")
            if chunk.get("render_generated_image", {}).get("image_chunk"):
                if chunk.get("render_generated_image", {}).get("image_chunk", {}).get("systemErrCode"):
                    response += f"Image generation error: " + chunk.get("render_generated_image", {}).get("image_chunk", {}).get("systemErrCode")
                else:
                    images.append(chunk.get("render_generated_image", {}).get("image_chunk"))
            if event.get("type") == "response.grok.output":
                error_message = event.get("output", {}).get("stream_error", {}).get("message")
            if event.get("type") == "response.done":
                break
        return {
            "message": response,
            "error": error_message,
            "images": images
        }
    async def close_connection(self):
        if hasattr(self, "connection") == False:
            return
        if self.connection.closed:
            return
        for i in self.tasks:
            i.cancel()
        await self.connection.close()
        logger.debug("Closed connection manually")
async def async_main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("link", help="link to twitter post")
    parser.add_argument("-m", "--max-size", type=float, help="max size in mb of a video")
    parser.add_argument("-r", "--return-url", action="store_true", help="returns urls of medias instead of download", default=False)
    parser.add_argument("-p", "--proxy", type=str, help="https/socks proxy to use")
    parser.add_argument("-d", "--dash",default=False, action="store_true", help="download dash video format instead of direct")
    parser.add_argument("-c", "--caption", action="store_true", help="burn in twitter given captions into the video")
    parser.add_argument("--credentials", "-f", help="Location containing credentials in JSON format, more on README.md", required=False)
    parser.add_argument("-dbg", "--debug", action="store_true", help="debug settings")
    args = parser.parse_args()
    if args.credentials is not None and os.path.exists(args.credentials) is False:
        raise FileNotFoundError(f"Couldn't find credentials file")
    elif args.credentials is not None:
        with open(args.credentials, "r") as f1:
            creds = json.load(f1)
    else:
        creds = None
    async with TwitterDownloader(args.proxy, args.debug, creds) as downloader:
        result = await downloader.download(link = args.link, max_size=args.max_size, return_media_url=args.return_url,video_format= "dash" if args.dash else "direct",caption_videos= args.caption)
    print(json.dumps(result, indent=4, ensure_ascii=False))
def main():
    asyncio.run(async_main())
if __name__ == "__main__":
    main()