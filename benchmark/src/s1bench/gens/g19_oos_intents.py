"""G19 oos_intents: intent catalogs with an out-of-scope option whose id lands anywhere in Clef's sort.

A world is a fictional telecom or bank intent catalog (10-49 intents plus one fallback option
whose id varies: ``none``, ``other``, ``zz_other``, ``aa_none``, ``unknown``, ``out_of_scope``)
and one customer request. The request expresses a pool intent that is in the catalog (40%), a
pool intent that is not (near-domain out of scope, 30%) or nothing the company handles
(far-domain, 30%). The gold is the catalog id whose pool key equals the request's intent, else the
fallback id. The full specification is ``specs/families/oos_intents.md``.

Labels are fixed before the scenario: the gold's rank in Clef's sorted option order comes from a
stratified uniform draw (``balanced_slot``), and the catalog is then built around it, choosing
which intents and which id alias of each (most intents have two, such as ``change_plan`` and
``plan_change``) sort before and after the gold.
"""

from __future__ import annotations

import random
import re
from functools import cache
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("keyword_overlap_oos", "negated_intent_word", "near_domain_oos")
NONE_IDS = ("none", "other", "zz_other", "aa_none", "unknown", "out_of_scope")
NONE_DESCRIPTIONS = (
    "None of the listed intents covers the request (out of scope)",
    "Fallback: the request is outside every intent in this catalog",
    "No catalog intent applies to what the customer is asking",
    "Out of scope: nothing in the catalog matches the request",
)
QIDS = ("route", "intent", "queue", "label", "topic")
STRESS_MAX_OPTIONS = 120
FAIR_MIN_INTENTS, FAIR_MAX_INTENTS = 10, 49
RANK_STRATA = 10

# Scenario slots (balanced_slot k=20): kind, negation role, control.
#   0-3 in-scope control, 4-7 in-scope with an offered negated intent,
#   8-11 near-domain OOS, 12-13 near-domain OOS + offered negation,
#   14-16 far-domain control, 17-18 far-domain keyword bait, 19 far bait + offered negation.
SCENARIOS: tuple[tuple[str, str, bool], ...] = (
    *[("in_scope", "none", True)] * 4,
    *[("in_scope", "offered", False)] * 4,
    *[("near_oos", "none", False)] * 4,
    *[("near_oos", "offered", False)] * 2,
    *[("far_oos", "none", True)] * 3,
    *[("far_oos", "bait", False)] * 2,
    ("far_oos", "bait_offered", False),
)

# --------------------------------------------------------------------------------------------
# Intent pools. Each row: "alias [alias]", description, "kw|kw", "near near", negation phrase,
# three customer requests. The first alias is the pool key. Aliases are unique across both pools.
# --------------------------------------------------------------------------------------------

_Row = tuple[str, str, str, str, str, tuple[str, str, str]]

TELECOM_ROWS: tuple[_Row, ...] = (
    (
        "activate_sim sim_activation",
        "Activate a newly received SIM card or eSIM on an existing line",
        "activate|activation|sim|esim",
        "replace_sim port_in",
        "activate a new SIM",
        (
            "The new SIM came in the mail today. What do I do so it starts working on my line?",
            "I got an eSIM QR code by email but my phone still says no service. How do I turn it on?",
            "Just swapped in the SIM card you sent me, how do I get it going?",
        ),
    ),
    (
        "replace_sim sim_replacement",
        "Order a replacement SIM card because the current one is damaged or the wrong size",
        "sim|replacement",
        "activate_sim lost_phone",
        "order a new SIM card",
        (
            "My SIM card snapped when I took it out. Can you send me another one?",
            "The SIM you gave me is too big for my new phone, I need a nano one.",
            "Phone keeps saying 'SIM not recognised' and the chip looks scratched. I need a new one.",
        ),
    ),
    (
        "port_in number_transfer_in",
        "Bring an existing phone number over from another carrier",
        "port|transfer|keep my number",
        "activate_sim change_number",
        "transfer my number in",
        (
            "I'm switching to you from Nordet Wireless and want to keep the number I've had for ten years.",
            "Can I bring my current cell number when I sign up with you?",
            "How long does it take to move my number over from my old provider?",
        ),
    ),
    (
        "port_out transfer_out_code",
        "Get the transfer code needed to move a number to a different carrier",
        "port|transfer|code",
        "port_in change_number",
        "move my number to another carrier",
        (
            "I'm leaving for another provider. What code do they need from you to take my number?",
            "My new carrier says they need my account number and a transfer PIN from you to move my line.",
            "Please give me what I need to port my number out to Fleuve Télécom.",
        ),
    ),
    (
        "cancel_service service_cancellation",
        "Close the account and end mobile or internet service permanently",
        "cancel|cancellation|close",
        "pause_service remove_line",
        "cancel my service",
        (
            "I'm moving in with my partner who already has internet. Please shut my account down for good at the end of the month.",
            "I want to cancel everything with you, phone and internet, effective Friday.",
            "How do I end my contract and close the account completely?",
        ),
    ),
    (
        "pause_service suspend_line",
        "Temporarily suspend a line (travel, seasonal) and resume it later",
        "suspend|pause|hold",
        "cancel_service roaming_pass",
        "put my line on hold",
        (
            "I'm in Florida from December to April. Can I put my line on hold and restart it when I'm back?",
            "Is there a way to suspend service on my cottage internet for the winter months only?",
            "I'll be overseas for six months on a work contract. I'd like my line paused until I return without losing the number.",
        ),
    ),
    (
        "change_plan plan_change",
        "Switch a line to a different monthly rate plan",
        "plan|rate plan",
        "data_topup add_line",
        "change my plan",
        (
            "I barely use 2 GB a month. Is there a cheaper plan I can move to?",
            "I'd like to switch my line to the unlimited plan starting next cycle.",
            "Can I go from the 40 dollar package to one with more data every month?",
        ),
    ),
    (
        "add_line new_line second_line",
        "Add another phone line with its own number to the existing account",
        "line|add a line",
        "change_plan smart_watch",
        "add a line",
        (
            "My daughter is getting her first phone. Can she be added to my account with her own number?",
            "I'd like a second line on my account for my work phone.",
            "How much would it cost to put my husband on my account with a new number?",
        ),
    ),
    (
        "remove_line line_removal",
        "Remove one line from a multi-line account while keeping the others",
        "line|remove",
        "cancel_service add_line",
        "remove a line",
        (
            "My son moved out and has his own provider now. Please take his number off my account but keep mine.",
            "We have four lines on the family account. I need to drop one of them.",
            "Can you remove the tablet line from my account? The other two stay.",
        ),
    ),
    (
        "data_topup top_up_data",
        "Buy a one-time extra data add-on for the current billing cycle",
        "data|add-on|top up",
        "change_plan data_usage",
        "buy more data",
        (
            "I've hit my data cap and it's only the 20th. Can I buy a few extra gigs just for this month?",
            "I need a one-time data boost to get me through the end of the cycle.",
            "Can I add 5 GB for this month only without changing anything else?",
        ),
    ),
    (
        "roaming_pass travel_pass",
        "Add a roaming or travel pass before going abroad",
        "roaming|abroad|travel",
        "international_calling pause_service",
        "add a travel pass",
        (
            "I'm flying to Portugal next Tuesday. What do I add so my phone works there without huge charges?",
            "Can you put a US day pass on my line for my trip to Vermont this weekend?",
            "Heading to Mexico for two weeks, I want to use my phone there for data and calls.",
        ),
    ),
    (
        "bill_explain explain_bill review_bill",
        "Explain the line items on a bill or why the monthly amount changed",
        "bill|explain",
        "bill_dispute data_usage",
        "go over my bill",
        (
            "My bill went from 65 to 82 dollars this month and I didn't change anything. Why?",
            "There's a line on my bill called 'network access adjustment'. What is that?",
            "Can someone walk me through what each item on this month's bill is for?",
        ),
    ),
    (
        "bill_dispute dispute_charge wrong_charge",
        "Dispute a specific charge the customer believes is wrong and wants removed",
        "dispute|charge|bill",
        "bill_explain payment_arrangement",
        "dispute a charge",
        (
            "You charged me 9.99 for a premium text service I never signed up for. Take it off, please.",
            "I was billed twice for the same month. I want the duplicate charge reversed.",
            "There's a 25 dollar installation fee on my bill but the tech never came. That needs to be removed.",
        ),
    ),
    (
        "payment_arrangement payment_extension",
        "Arrange more time or instalments to pay an overdue bill",
        "payment|overdue|extension",
        "autopay_setup bill_explain",
        "set up a payment arrangement",
        (
            "I lost my job last month and can't pay the full bill by the due date. Can I pay it in two parts?",
            "My account is past due. Is it possible to get until the 15th before you cut me off?",
            "Could I spread the 240 dollars I owe over three months?",
        ),
    ),
    (
        "autopay_setup preauthorized_payment",
        "Turn automatic monthly bill payments on or off",
        "automatic|autopay|pre-authorized",
        "payment_arrangement paper_bill",
        "set up automatic payments",
        (
            "I keep forgetting to pay. Can the bill just come out of my bank account every month?",
            "I'd like to switch from paying by hand to automatic withdrawals on the due date.",
            "How do I sign up so my phone bill is paid automatically each month?",
        ),
    ),
    (
        "update_payment_card card_on_file",
        "Update the credit card stored on file for paying the bill",
        "card|credit card|expired",
        "payment_arrangement bill_explain",
        "update my card",
        (
            "My credit card expired and I got a new one. How do I change the card you charge every month?",
            "Please swap the card on my account for the new one my bank just sent me.",
            "The card you have on file was replaced after some fraud. I need to give you the new number.",
        ),
    ),
    (
        "paper_bill ebill_settings",
        "Switch between paper bills by mail and electronic bills",
        "paper|ebill|e-bill|email",
        "update_contact bill_explain",
        "get paper bills",
        (
            "Please stop mailing me paper bills, I only want them by email.",
            "My mother doesn't use email. Can her bills be sent by post again?",
            "How do I go paperless for my monthly statements?",
        ),
    ),
    (
        "internet_outage outage_report",
        "Report home internet that is completely down",
        "outage|down|internet",
        "slow_internet tech_visit",
        "report an outage",
        (
            "Internet's been completely dead since 7 this morning. Every light on the modem is red.",
            "Nothing connects at home, no Wi-Fi, no wired, nothing. Is there an outage in Rimouski?",
            "Our home connection died last night and still hasn't come back at all.",
        ),
    ),
    (
        "slow_internet internet_speed",
        "Troubleshoot home internet that works but is slow or cuts out briefly",
        "slow|speed|internet",
        "internet_outage wifi_password",
        "speed up my internet",
        (
            "I pay for 500 Mbps but speed tests show 40. What's going on?",
            "Video calls keep stuttering in the evening even though the internet is technically up.",
            "The Wi-Fi works but pages take forever to load since last week.",
        ),
    ),
    (
        "wifi_password modem_password",
        "Change or recover the Wi-Fi network name or password",
        "wi-fi|wifi|password",
        "slow_internet login_help",
        "change my Wi-Fi password",
        (
            "I forgot the Wi-Fi password and the sticker on the modem is worn off.",
            "How do I rename my home network and give it a new password?",
            "My ex knows our Wi-Fi password. I want to change it today.",
        ),
    ),
    (
        "modem_return return_equipment",
        "Return rented equipment such as a modem or TV box",
        "return|modem|equipment",
        "cancel_service move_service",
        "return the modem",
        (
            "I closed my internet last month and still have your modem. Where do I drop it off?",
            "I have an old TV box I'm renting from you that I no longer use. How do I send it back?",
            "What's the address to mail back the rental equipment?",
        ),
    ),
    (
        "tech_visit technician_booking",
        "Book, move or cancel a technician appointment at home",
        "technician|appointment|tech",
        "internet_outage move_service",
        "book a technician",
        (
            "The installer is booked for Thursday but I have to work. Can we move it to Saturday?",
            "I need someone to come run a cable to my basement office. When can a tech come?",
            "Please call off the technician visit for tomorrow, we fixed it ourselves.",
        ),
    ),
    (
        "move_service service_move",
        "Move home internet or TV service to a new address",
        "move|moving|new address",
        "tech_visit update_contact",
        "move my service",
        (
            "We're moving to Lévis on July 1st and want to bring our internet with us.",
            "I bought a condo across town. How do I get my internet and TV switched over to the new place?",
            "Can my service be set up at my new apartment the same day it's shut off at the old one?",
        ),
    ),
    (
        "tv_channels channel_lineup",
        "Add or remove TV channels or theme packs",
        "channel|tv|theme pack",
        "streaming_bundle promo_code",
        "change my TV channels",
        (
            "I'd like to add the French sports pack before hockey season starts.",
            "Please drop the movie channels from my TV package, we never watch them.",
            "Can I swap the kids' theme pack for the documentary one?",
        ),
    ),
    (
        "no_signal coverage_issue weak_signal",
        "Report no mobile signal or poor coverage in an area",
        "signal|coverage|bars",
        "internet_outage home_phone",
        "report a coverage problem",
        (
            "My cell has had zero bars at my house in Saint-Siméon for a week.",
            "Calls drop every time I drive past the bridge. Is coverage bad there?",
            "I can't make calls at my new office, the phone just says no service.",
        ),
    ),
    (
        "voicemail_setup voicemail_reset",
        "Set up voicemail or reset the voicemail password",
        "voicemail|mailbox",
        "spam_calls change_number",
        "set up my voicemail",
        (
            "I forgot my voicemail password and can't hear my messages.",
            "How do I record a new greeting for my voicemail?",
            "People say my mailbox isn't set up when they call. How do I set it up?",
        ),
    ),
    (
        "spam_calls call_blocking",
        "Block unwanted spam calls or robocalls",
        "spam|block|robocall",
        "voicemail_setup change_number",
        "block numbers",
        (
            "I get five robocalls a day about duct cleaning. Can you stop them?",
            "How do I block one number that keeps calling me at night?",
            "Is there a filter for junk calls on my line?",
        ),
    ),
    (
        "lost_phone device_lost_stolen stolen_device",
        "Report a lost or stolen phone and block the device",
        "lost|stolen",
        "replace_sim device_repair",
        "report my phone stolen",
        (
            "Someone took my phone from my bag on the bus. Can you block it so nobody uses my line?",
            "I left my phone in a taxi and it's gone. What do I do so I'm not charged for calls?",
            "My cellphone was stolen last night. Please blacklist it.",
        ),
    ),
    (
        "device_repair repair_device",
        "Get a damaged or faulty phone repaired",
        "repair|broken|fix",
        "lost_phone trade_in",
        "repair my phone",
        (
            "My screen cracked when I dropped it. Where can I get it fixed?",
            "The phone I bought from you won't charge anymore. It's still under warranty.",
            "Speaker on my phone stopped working. Can you repair it?",
        ),
    ),
    (
        "upgrade_phone phone_upgrade",
        "Check eligibility and order a new phone as a hardware upgrade",
        "upgrade|new phone",
        "trade_in device_repair",
        "upgrade my phone",
        (
            "My contract is almost done. Am I eligible for a new phone yet?",
            "I want to get the latest model. What would it cost me on my current plan?",
            "Can I order a new device now or do I have to wait until my term ends?",
        ),
    ),
    (
        "unlock_device device_unlock",
        "Unlock a phone so it accepts other carriers' SIM cards",
        "unlock|unlocked",
        "port_out roaming_pass",
        "unlock my phone",
        (
            "I want to use a local SIM when I'm in Japan. Can you unlock my phone?",
            "I'm selling my old phone and the buyer needs it to work on any network. Can you unlock it?",
            "How do I get my device carrier-unlocked?",
        ),
    ),
    (
        "order_status track_order",
        "Track the delivery of a phone or equipment order",
        "order|delivery|tracking",
        "upgrade_phone activate_sim",
        "track an order",
        (
            "I ordered a phone online on Monday and haven't received a shipping update. Where is it?",
            "The tracking number you sent doesn't work. When is my modem arriving?",
            "Has my new phone shipped yet?",
        ),
    ),
    (
        "data_usage usage_check",
        "Check how much data, talk or text has been used this cycle",
        "usage|data|used",
        "data_topup bill_explain",
        "check my usage",
        (
            "How much data do I have left before the cycle resets?",
            "Can you tell me how many gigs I've gone through this month?",
            "I want to see my usage so far, I think my kid is streaming too much.",
        ),
    ),
    (
        "parental_controls content_filters",
        "Set content filters or usage limits on a child's line",
        "parental|filter|limit",
        "data_usage add_line",
        "set parental controls",
        (
            "My 11-year-old has a phone on my account. Can I block adult websites on it?",
            "Is there a way to stop my son's line from using data after 10 p.m.?",
            "I want to restrict what apps my daughter can download on her line.",
        ),
    ),
    (
        "international_calling long_distance_addon overseas_calling",
        "Add an international long-distance calling package",
        "international|long distance|overseas",
        "roaming_pass change_plan",
        "add long distance",
        (
            "I call my parents in Haiti every week from home. Is there a package for that?",
            "What would it cost to add unlimited calls to France on my plan?",
            "I need to call Morocco a lot for the next few months, from here in Québec.",
        ),
    ),
    (
        "change_number new_number swap_number",
        "Get a different phone number for an existing line",
        "new number",
        "spam_calls port_in",
        "change my number",
        (
            "Someone has been harassing me. I'd like a brand new phone number.",
            "Can I pick a number with a 418 area code instead of my current one?",
            "I want to change my cell number but keep everything else the same.",
        ),
    ),
    (
        "account_owner ownership_transfer",
        "Transfer account ownership to another person",
        "owner|ownership",
        "update_contact business_account",
        "transfer ownership of the account",
        (
            "My son is 18 now and wants the whole account in his own name. How do we do that?",
            "My husband passed away and the account is in his name. I need it in mine.",
            "I'm handing my phone account over to my sister completely, bills and all.",
        ),
    ),
    (
        "update_contact contact_details",
        "Update the email, mailing address or contact phone on the account",
        "email|address|contact",
        "paper_bill login_help",
        "update my contact info",
        (
            "I have a new email address and want my notices to go there.",
            "Please change the mailing address on my account to my P.O. box.",
            "The contact phone on my file is my old landline. Can you switch it to my cell?",
        ),
    ),
    (
        "login_help password_reset",
        "Recover access to the online account or mobile app login",
        "login|log in|password|app",
        "wifi_password update_contact",
        "reset my password",
        (
            "I can't log in to the app, it says my password is wrong and the reset email never comes.",
            "My online account is locked after too many tries. How do I get back in?",
            "Forgot the username for my customer portal.",
        ),
    ),
    (
        "loyalty_points rewards_balance",
        "Check or redeem loyalty reward points",
        "points|rewards|loyalty",
        "promo_code upgrade_phone",
        "use my points",
        (
            "How many reward points do I have, and can I use them toward a new phone?",
            "I'd like to redeem my loyalty points for a bill credit.",
            "Do my points expire at the end of the year?",
        ),
    ),
    (
        "promo_code apply_promo",
        "Apply a promotional code or check an advertised offer",
        "promo|offer|code",
        "loyalty_points change_plan",
        "apply a promo code",
        (
            "I saw a flyer for 10 dollars off a month for new customers. Can I get that too?",
            "I have a promo code from the hockey arena, where do I enter it?",
            "Your website shows a back-to-school deal. Does it apply to my line?",
        ),
    ),
    (
        "hotspot_setup tethering",
        "Turn on mobile hotspot or tethering",
        "hotspot|tethering",
        "data_usage slow_internet",
        "use my phone as a hotspot",
        (
            "How do I share my phone's data with my laptop on the train?",
            "My hotspot option is greyed out. Is it blocked on my plan?",
            "Can I use my cell as a hotspot for my tablet?",
        ),
    ),
    (
        "trade_in device_trade_in",
        "Get a trade-in value for an old phone",
        "trade-in|trade in|old phone",
        "upgrade_phone device_repair",
        "trade in my phone",
        (
            "What would you give me for my three-year-old phone if I hand it in?",
            "Do you take old devices for credit? Mine still works fine.",
            "How much is a trade-in worth for a phone with a cracked back?",
        ),
    ),
    (
        "privacy_request personal_data_request",
        "Request a copy or deletion of the personal data the company holds",
        "personal data|privacy|personal information",
        "update_contact complaint_escalation",
        "get my personal data",
        (
            "Under the privacy law I want a copy of all the information you keep on me.",
            "Please delete the personal information you hold about me from my old account.",
            "What do you store about my browsing and location? I want a full report.",
        ),
    ),
    (
        "complaint_escalation formal_complaint supervisor_request",
        "File a formal complaint or ask to escalate to a manager",
        "complaint|manager|escalate",
        "bill_dispute privacy_request",
        "file a complaint",
        (
            "This is my fourth call about the same problem and nobody has fixed it. I want to speak to a supervisor.",
            "I'd like to lodge an official complaint about how your agent treated me.",
            "Please escalate my case, the staff at the kiosk were rude and refused to help.",
        ),
    ),
    (
        "store_hours store_locator",
        "Find a store location or its opening hours",
        "store|hours|location",
        "tech_visit device_repair",
        "find a store",
        (
            "Is the store at Place Fleurie open on Sunday?",
            "Where's your closest shop to Chicoutimi?",
            "What time does the kiosk in the Galeries du Fjord close tonight?",
        ),
    ),
    (
        "prepaid_refill refill_prepaid",
        "Add money to a prepaid account balance",
        "prepaid|refill|top up|balance",
        "data_topup change_plan",
        "add money to my prepaid account",
        (
            "My pay-as-you-go balance is almost empty. How do I put 25 dollars on it?",
            "Can I reload my prepaid phone over the phone with a credit card?",
            "I need to refill my prepaid account before my monthly renewal date.",
        ),
    ),
    (
        "home_phone landline_service residential_phone",
        "Set up or fix a home landline phone line",
        "landline|home phone",
        "no_signal internet_outage",
        "fix my home phone",
        (
            "My landline has no dial tone since the storm.",
            "We'd like to add a home phone to our internet bundle for my grandmother.",
            "There's a loud crackle on our house phone whenever it rains.",
        ),
    ),
    (
        "sim_pin_locked puk_code",
        "Get the PUK code for a SIM locked after too many PIN attempts",
        "puk|pin|locked",
        "activate_sim login_help",
        "get a PUK code",
        (
            "I typed the wrong PIN three times and now my phone asks for a PUK. What is it?",
            "My SIM is locked and wants an 8-digit code I don't have.",
            "Phone says 'SIM blocked, enter PUK'. Help.",
        ),
    ),
    (
        "streaming_bundle streaming_addon",
        "Add or remove a bundled streaming subscription",
        "streaming|subscription",
        "tv_channels promo_code",
        "add a streaming service",
        (
            "Can I add the music streaming bundle to my plan and pay through my bill?",
            "I want to remove the video streaming subscription that's included in my package.",
            "Please switch my bundled streaming service from the music one to the video one.",
        ),
    ),
    (
        "smart_watch wearable_line",
        "Connect a smartwatch or tablet to the shared data plan",
        "smartwatch|watch|tablet",
        "add_line data_usage",
        "connect my watch",
        (
            "I just bought a smartwatch with cellular. How do I link it to my phone number?",
            "I'd like my new cellular tablet to draw from my shared data plan instead of its own.",
            "How do I add my watch so it works when I go running without my phone?",
        ),
    ),
    (
        "business_account business_services small_business_lines",
        "Open or manage an account for a company",
        "business|company",
        "add_line account_owner",
        "open a business account",
        (
            "I'm starting a landscaping company and want to open an account in the company's name.",
            "Can my company's lines get a single invoice with our GST number?",
            "Who handles corporate accounts? We have 30 employees.",
        ),
    ),
)

BANK_ROWS: tuple[_Row, ...] = (
    (
        "activate_card card_activation",
        "Activate a newly received debit or credit card",
        "activate|activation|card",
        "card_not_arrived change_pin",
        "activate a card",
        (
            "My new credit card arrived today. What do I need to do before I can use it?",
            "How do I turn on the replacement debit card you mailed me?",
            "The sticker on my card says to call to activate it. Can I do it here?",
        ),
    ),
    (
        "lost_card report_lost_card",
        "Report a lost or stolen card and block it",
        "lost|stolen|card",
        "replace_damaged_card card_declined",
        "report my card lost",
        (
            "I can't find my wallet anywhere. Please block my debit card right away.",
            "My credit card was stolen at the gym this morning.",
            "I dropped my card somewhere downtown last night and I can't find it.",
        ),
    ),
    (
        "card_not_arrived card_delivery undelivered_card",
        "Check on a new or replacement card that has not arrived in the mail",
        "arrived|mail|delivery",
        "activate_card lost_card",
        "check on a card in the mail",
        (
            "You said my new card would arrive in 7 days. It's been three weeks.",
            "My replacement card still hasn't shown up. Was it sent to the right address?",
            "When should I expect the renewed credit card in the mail?",
        ),
    ),
    (
        "card_declined declined_payment payment_declined",
        "Find out why a card payment was declined",
        "declined|refused",
        "credit_limit lost_card",
        "ask why my card was declined",
        (
            "My card got refused at the grocery store even though I have money in my account.",
            "Why was my payment at the gas station declined twice yesterday?",
            "I tried to buy concert tickets online with my card and it was rejected.",
        ),
    ),
    (
        "replace_damaged_card card_replacement",
        "Replace a card that is damaged or has stopped working",
        "damaged|replace|replacement|card",
        "lost_card activate_card",
        "replace my card",
        (
            "The chip on my debit card is cracked and the terminals won't read it.",
            "My card got bent in my wallet and stopped working. Can I get a new one?",
            "The magnetic strip on my credit card is worn out. Please send me another.",
        ),
    ),
    (
        "change_pin pin_change",
        "Change or reset a card PIN",
        "pin",
        "activate_card online_banking_login",
        "change my PIN",
        (
            "I forgot the PIN for my debit card. How do I set a new one?",
            "I'd like to pick a different PIN for my credit card.",
            "Can I reset my card PIN without going into a branch?",
        ),
    ),
    (
        "credit_limit limit_increase raise_credit_limit",
        "Request a higher credit limit (the maximum balance) on a credit card",
        "limit|credit limit|increase",
        "card_upgrade contactless_limit",
        "raise my limit",
        (
            "I'm buying furniture next month. Can my credit card limit go from 3,000 to 6,000?",
            "I keep maxing out my card. I'd like a bigger limit.",
            "Is it possible to raise the spending ceiling on my credit card?",
        ),
    ),
    (
        "check_balance balance_inquiry view_balance",
        "Check the current balance of an account",
        "balance",
        "statement_copy transfer_not_received",
        "check my balance",
        (
            "How much money is in my chequing account right now?",
            "What's my savings balance as of today?",
            "Can you tell me what's left in my account before rent comes out?",
        ),
    ),
    (
        "dispute_transaction transaction_dispute",
        "Dispute a card transaction the customer does not recognise or never received",
        "dispute|unrecognised|charge",
        "fraud_report lost_card",
        "dispute a charge",
        (
            "There's a 189 dollar charge from an online store I've never heard of on my card.",
            "I paid for a table with my card, it was never delivered and the seller stopped answering. I want my money back.",
            "Two purchases from a hotel in Toronto are on my card and I wasn't there.",
        ),
    ),
    (
        "send_money money_transfer_send",
        "Send money to another person by email or text transfer",
        "send money|transfer|e-transfer",
        "transfer_not_received wire_transfer",
        "send money",
        (
            "How do I send 40 dollars to my roommate using her email?",
            "I want to pay my nephew back by e-transfer to his phone number.",
            "Can I send money to my sister's cell number? She banks somewhere else.",
        ),
    ),
    (
        "transfer_not_received pending_transfer",
        "Trace a transfer that was sent but has not arrived",
        "transfer|pending|not received",
        "send_money check_balance",
        "trace a transfer",
        (
            "I sent my landlord a transfer on Friday and he says he still doesn't have it.",
            "My friend's money transfer shows as completed on her side but nothing's in my account.",
            "A wire I sent to my cousin in Lyon four days ago hasn't landed. Where is it?",
        ),
    ),
    (
        "wire_transfer international_wire",
        "Send an international wire transfer",
        "wire|international|swift",
        "send_money foreign_exchange",
        "send a wire",
        (
            "I need to send 5,000 euros to a notary in Belgium for a property purchase.",
            "What information do I need to wire money to a bank account in Senegal?",
            "How do I send an international wire for my daughter's tuition in Scotland?",
        ),
    ),
    (
        "open_account account_opening",
        "Open a new personal chequing or savings account",
        "open|new account",
        "close_account joint_account",
        "open an account",
        (
            "I'd like to open a savings account for my emergency fund.",
            "I just moved to Québec from Ontario. What do I need to start banking with you?",
            "Can I set up a second chequing account online?",
        ),
    ),
    (
        "close_account account_closure terminate_account",
        "Close a bank account",
        "close|closure|cancel",
        "open_account joint_account",
        "close my account",
        (
            "I don't use my old savings account anymore. Please close it and move the money to chequing.",
            "How do I shut down my chequing account? I'm switching banks.",
            "I'd like to close the account I opened for my son's hockey fees.",
        ),
    ),
    (
        "direct_deposit payroll_deposit",
        "Set up direct deposit of pay or pension into an account",
        "direct deposit|deposit|payroll",
        "mobile_deposit recurring_transfer",
        "set up direct deposit",
        (
            "How do I get my pension paid directly into my savings account?",
            "I'd like my paycheque to go into my new account instead of the old one.",
            "My employer pays by deposit. How do I switch it to the account I just opened?",
        ),
    ),
    (
        "void_cheque cheque_specimen",
        "Get a void cheque or a printable account details form",
        "void cheque|cheque|specimen",
        "order_cheques mobile_deposit",
        "get a void cheque",
        (
            "My landlord needs a void cheque but I don't have any paper cheques. Can I print something?",
            "Where in the app can I download the form with my transit and account numbers?",
            "I need a specimen cheque for the daycare's pre-authorized debit.",
        ),
    ),
    (
        "order_cheques cheque_book",
        "Order a new book of cheques",
        "order|cheque|cheque book",
        "void_cheque stop_payment",
        "order cheques",
        (
            "I'm on my last cheque. Can you send me a new booklet?",
            "I'd like to get 50 personalized cheques with my new address.",
            "How do I order more cheques for my business account?",
        ),
    ),
    (
        "stop_payment cancel_cheque",
        "Stop payment on a cheque or a pre-authorized debit",
        "stop payment|stop|cancel",
        "order_cheques bill_payment",
        "stop a payment",
        (
            "I wrote a cheque to a contractor who never showed up. Can you stop it before he cashes it?",
            "Please cancel the pre-authorized debit the gym set up on my chequing before the next withdrawal.",
            "Please put a stop on cheque number 214.",
        ),
    ),
    (
        "mortgage_rate mortgage_renewal renew_mortgage",
        "Ask about mortgage rates or renewing a mortgage",
        "mortgage",
        "loan_application term_deposit",
        "renew my mortgage",
        (
            "My mortgage comes up for renewal in March. What rate can you offer me?",
            "What's your current five-year fixed mortgage rate?",
            "Our mortgage term ends soon; can you tell me what renewal would cost?",
        ),
    ),
    (
        "loan_application personal_loan",
        "Apply for a personal loan or line of credit",
        "loan|line of credit|borrow",
        "mortgage_rate credit_limit",
        "apply for a loan",
        (
            "I need about 8,000 dollars to replace my car's transmission. Can I borrow that?",
            "I'd like to apply for a line of credit for home renovations.",
            "What's the process to get a personal loan to consolidate my debts?",
        ),
    ),
    (
        "tfsa_room tax_free_savings",
        "Ask about tax-free savings account contribution room or contributions",
        "tfsa|tax-free",
        "retirement_savings term_deposit",
        "add to my TFSA",
        (
            "How much more can I put in my TFSA this year?",
            "I want to move 2,000 dollars from chequing into my tax-free savings account.",
            "Did I go over my tax-free contribution room last year?",
        ),
    ),
    (
        "retirement_savings rrsp_contribution",
        "Contribute to or ask about a retirement savings plan",
        "rrsp|retirement",
        "tfsa_room tax_slips",
        "contribute to my RRSP",
        (
            "I'd like to put 3,000 into my RRSP before the deadline.",
            "Can I set up monthly contributions to my retirement savings?",
            "How much RRSP room do I have left?",
        ),
    ),
    (
        "term_deposit gic_rates",
        "Ask about GIC or term deposit rates",
        "gic|term deposit",
        "savings_rate tfsa_room",
        "buy a GIC",
        (
            "What's the rate on a one-year GIC right now?",
            "I have 10,000 I won't need for two years. What would a term deposit pay?",
            "Do you have any cashable GICs?",
        ),
    ),
    (
        "account_fees fees_inquiry service_fees",
        "Ask about monthly account fees or a service fee that was charged",
        "fee|service charge",
        "overdraft check_balance",
        "ask about my fees",
        (
            "Why was I charged a 4.95 monthly fee on my chequing account?",
            "Which account package has no monthly fees for seniors?",
            "What does it cost to use another bank's ATM with my card?",
        ),
    ),
    (
        "overdraft overdraft_protection",
        "Set up or ask about overdraft protection",
        "overdraft",
        "account_fees loan_application",
        "add overdraft protection",
        (
            "I want a cushion so my payments don't bounce if I'm short. Do you offer that?",
            "How much overdraft protection could I get on my chequing account?",
            "Can you remove the overdraft feature from my account? I don't want to go negative.",
        ),
    ),
    (
        "foreign_exchange currency_order purchase_currency",
        "Order foreign currency cash or ask exchange rates",
        "currency|exchange",
        "wire_transfer travel_notice",
        "order foreign cash",
        (
            "Can I order 500 euros in cash to pick up at my branch before my trip?",
            "What's your exchange rate for Mexican pesos today?",
            "I need US cash for a weekend in Vermont. How do I get some?",
        ),
    ),
    (
        "travel_notice travel_notification",
        "Tell the bank about upcoming travel so the card keeps working abroad",
        "travel|abroad|trip",
        "foreign_exchange card_declined",
        "set a travel notice",
        (
            "I'm going to Morocco for three weeks. Do I need to tell you so my card isn't blocked?",
            "Please note on my file that I'll be in Japan from the 3rd to the 20th.",
            "Heading to Costa Rica next month. Will my credit card work there or should I warn you first?",
        ),
    ),
    (
        "online_banking_login login_locked",
        "Recover access to online banking or a locked login",
        "login|log in|password|locked",
        "change_pin address_change",
        "reset my online banking password",
        (
            "I'm locked out of online banking after entering the wrong password.",
            "The app won't accept my card number and password anymore.",
            "I forgot my security answer and now I can't sign in on the website.",
        ),
    ),
    (
        "mobile_deposit cheque_deposit_app photo_deposit",
        "Deposit a cheque by taking a photo in the mobile app",
        "deposit|cheque|photo",
        "direct_deposit void_cheque",
        "deposit a cheque",
        (
            "How do I deposit a cheque with my phone's camera?",
            "The app keeps rejecting the picture of my cheque. What am I doing wrong?",
            "Is there a maximum amount for a cheque I deposit through the app?",
        ),
    ),
    (
        "atm_issue atm_cash_problem withdrawal_problem",
        "Report an ATM that dispensed the wrong amount of cash or kept a deposit",
        "atm|machine",
        "check_balance mobile_deposit",
        "report an ATM problem",
        (
            "The ATM on Rue Racine took 200 dollars from my account but didn't give me the money.",
            "The ATM at the Galeries du Fjord gave me 60 dollars less than I asked for.",
            "I deposited cash at the ATM and it's not showing up.",
        ),
    ),
    (
        "statement_copy bank_statement",
        "Get a copy of an account statement",
        "statement",
        "tax_slips check_balance",
        "get a statement",
        (
            "I need my bank statements from January to June for my apartment application.",
            "Where can I download last month's statement as a PDF?",
            "Can you mail me a paper copy of my March statement?",
        ),
    ),
    (
        "tax_slips tax_documents",
        "Get tax slips such as interest income or contribution receipts",
        "tax|slip|receipt",
        "statement_copy retirement_savings",
        "get my tax slips",
        (
            "My accountant is asking for the T5 slip for my savings interest.",
            "Where do I find my RRSP contribution receipt for this year's taxes?",
            "I never received my tax slips by mail. Can I get them online?",
        ),
    ),
    (
        "address_change update_address",
        "Update the mailing address on file",
        "address|moved",
        "card_not_arrived online_banking_login",
        "change my address",
        (
            "I moved to a new apartment in Gatineau. Please update my address.",
            "My mail is still going to my parents' house. I need my file changed to my place.",
            "How do I change the mailing address on all my accounts?",
        ),
    ),
    (
        "joint_account add_joint_holder shared_account",
        "Add or remove a joint holder on an account",
        "joint",
        "power_of_attorney close_account",
        "add someone to my account",
        (
            "My wife and I want to make my savings account a joint one.",
            "We separated. How do I take my ex off our shared chequing account?",
            "Can my partner be added as a co-owner on my account?",
        ),
    ),
    (
        "power_of_attorney poa_registration",
        "Register a power of attorney for someone's accounts",
        "power of attorney|mandate",
        "joint_account estate_settlement",
        "register a power of attorney",
        (
            "I have power of attorney for my father now. What do you need to register it?",
            "My mother is in long-term care. I need legal authority to pay her bills from her account.",
            "How do I give my son a mandate to manage my banking if I can't?",
        ),
    ),
    (
        "estate_settlement deceased_account succession_file",
        "Handle the accounts of a deceased customer",
        "deceased|estate|passed away",
        "power_of_attorney joint_account",
        "settle an estate",
        (
            "My father passed away last month. What happens to his accounts?",
            "I'm the liquidator of my aunt's estate. How do I access her savings to pay the funeral?",
            "Who do I talk to about my late husband's accounts and the will?",
        ),
    ),
    (
        "fraud_report scam_report",
        "Report a suspicious call, text or email pretending to be the bank",
        "scam|suspicious|phishing|fraud",
        "dispute_transaction lost_card",
        "report a scam",
        (
            "I got a text saying my account needs verifying, with a link to click. Is that really you?",
            "Someone called claiming to be from your fraud department and asked for my PIN.",
            "I received an email with your logo asking me to confirm my password. Looks fake.",
        ),
    ),
    (
        "pay_credit_card credit_card_payment",
        "Make a payment toward a credit card balance",
        "credit card|payment|pay",
        "check_balance rewards_points",
        "pay my credit card",
        (
            "I want to pay off my whole credit card balance from my chequing account.",
            "How do I make the minimum payment on my card before the due date?",
            "Can I pay 500 dollars toward my credit card today?",
        ),
    ),
    (
        "rewards_points cash_back_rewards",
        "Check or redeem credit card reward points or cash back",
        "rewards|points|cash back",
        "card_upgrade pay_credit_card",
        "redeem my points",
        (
            "How many points have I built up on my travel card?",
            "I want to use my cash back to lower my card balance.",
            "Can I turn my reward points into a gift card for the hardware store?",
        ),
    ),
    (
        "branch_appointment appointment_booking schedule_advisor",
        "Book an appointment with an advisor",
        "appointment|advisor|meeting",
        "branch_hours mortgage_rate",
        "book an appointment",
        (
            "I'd like to sit down with an advisor next week to talk about my savings goals.",
            "Can I book a meeting at the Sainte-Foy branch for Thursday afternoon?",
            "I need to see someone in person about my finances. When is the next opening?",
        ),
    ),
    (
        "branch_hours branch_locator opening_hours",
        "Find a branch or its opening hours",
        "branch|hours|open",
        "branch_appointment atm_issue",
        "find a branch",
        (
            "Is the Rue Racine branch open on Saturday morning?",
            "Where's the nearest branch to Baie-Saint-Paul?",
            "What time does your Lebourgneuf location close today?",
        ),
    ),
    (
        "business_banking company_banking small_business_banking",
        "Open or manage a business bank account",
        "business|company",
        "loan_application branch_appointment",
        "open a business account",
        (
            "I just registered my bakery as a company and need an account in its name.",
            "Who manages accounts for small businesses? I'd like to move my shop's banking here.",
            "What paperwork do I need to open an account for my snow-removal company?",
        ),
    ),
    (
        "bill_payment pay_bill",
        "Pay a utility, tax or other company's bill from an account",
        "bill|pay|utility",
        "recurring_transfer stop_payment",
        "pay a bill",
        (
            "How do I add Hydro as a payee so I can pay my electricity bill?",
            "I want to pay my property tax bill to the city from my chequing.",
            "Can I schedule my internet bill payment for the 28th?",
        ),
    ),
    (
        "recurring_transfer scheduled_transfer",
        "Set up a recurring transfer between the customer's own accounts",
        "recurring|transfer",
        "send_money bill_payment",
        "set up a recurring transfer",
        (
            "Every payday I want 100 dollars moved from chequing to savings automatically.",
            "Can I set up a weekly transfer from my chequing to my vacation savings account?",
            "Please set up an automatic move of 200 dollars every two weeks from my chequing to my high-interest savings.",
        ),
    ),
    (
        "credit_report credit_score score_inquiry",
        "Ask about a credit score or credit report",
        "credit score|credit report",
        "loan_application credit_limit",
        "check my credit score",
        (
            "Can I see my credit score in the app?",
            "There's an account on my credit report I don't recognize. What do I do?",
            "Will applying for a card hurt my credit rating?",
        ),
    ),
    (
        "card_upgrade card_type_change switch_card_product",
        "Switch to a different credit card product",
        "upgrade|card type|switch",
        "rewards_points credit_limit",
        "switch my card",
        (
            "I'd like to move from my no-fee card to the travel rewards card.",
            "Can I upgrade my credit card to one with airport lounge access?",
            "I want a card with a lower interest rate instead of my current one.",
        ),
    ),
    (
        "student_account student_banking",
        "Ask about student accounts or student lines of credit",
        "student",
        "credit_report savings_rate",
        "open a student account",
        (
            "I'm starting at Cégep in the fall. Do you have a no-fee account for students?",
            "My daughter needs a student line of credit for university. How does it work?",
            "What perks come with your student banking package?",
        ),
    ),
    (
        "savings_rate interest_rate_savings",
        "Ask the interest rate paid on a savings account",
        "interest|savings rate",
        "term_deposit open_account",
        "ask about savings interest",
        (
            "What interest does your high-interest savings account pay right now?",
            "Has the rate on my savings account gone down this month?",
            "How much interest would I earn on 20,000 in your savings account?",
        ),
    ),
    (
        "contactless_limit tap_limit",
        "Change or ask about the contactless tap payment limit",
        "tap|contactless",
        "credit_limit card_declined",
        "change my tap limit",
        (
            "My card won't let me tap for anything over 100 dollars. Can that be raised?",
            "Can I turn off tap payments on my debit card completely?",
            "What's the maximum I can pay by tapping my card?",
        ),
    ),
    (
        "digital_wallet virtual_card",
        "Add a card to a phone's digital wallet",
        "wallet|digital wallet",
        "contactless_limit activate_card",
        "add my card to my phone wallet",
        (
            "How do I add my debit card to the wallet on my phone so I can pay with it?",
            "My credit card won't load into my phone's wallet app.",
            "Can I pay with my watch if I link my card?",
        ),
    ),
    (
        "refund_status merchant_refund",
        "Check on a refund a merchant says it already issued",
        "refund",
        "check_balance pay_credit_card",
        "check on a refund",
        (
            "The store says they refunded my 75 dollars a week ago but I don't see it on my card.",
            "When will the airline's refund show up in my account?",
            "A merchant gave me a credit slip for a return. How long until it posts?",
        ),
    ),
    (
        "account_freeze frozen_account restricted_account",
        "Find out why an account is frozen or restricted",
        "frozen|freeze|restricted",
        "fraud_report check_balance",
        "unfreeze my account",
        (
            "I can't withdraw anything and the app says my account is restricted. Why?",
            "My account was frozen this morning with no warning. What happened?",
            "Why can't I make any transactions on my savings account since Monday?",
        ),
    ),
)

# Pairs whose descriptions could both be defended for one of the pair's requests: never offered
# together when either is the request's intent (symmetric).
CONFLICTS: tuple[tuple[str, str], ...] = (
    ("port_out", "cancel_service"),
    ("autopay_setup", "update_payment_card"),
    ("account_owner", "remove_line"),
    ("hotspot_setup", "smart_watch"),
    ("direct_deposit", "void_cheque"),
    ("student_account", "loan_application"),
    ("student_account", "open_account"),
    ("business_banking", "open_account"),
    ("card_declined", "account_freeze"),
    ("refund_status", "dispute_transaction"),
    ("pay_credit_card", "bill_payment"),
    ("tfsa_room", "recurring_transfer"),
    ("atm_issue", "dispute_transaction"),
    ("account_fees", "dispute_transaction"),
)

# Cross-domain topic groups: in the merged stress catalog an intent of the other domain that
# shares a group with any intent the request names is never added.
GROUPS: dict[str, tuple[str, ...]] = {
    "activation": ("activate_sim", "activate_card"),
    "lost": ("lost_phone", "lost_card"),
    "billing": ("bill_explain", "bill_dispute", "payment_arrangement", "dispute_transaction", "account_fees"),
    "autopay": ("autopay_setup", "update_payment_card", "stop_payment", "bill_payment", "pay_credit_card"),
    "documents": ("paper_bill", "statement_copy", "tax_slips"),
    "travel": ("roaming_pass", "international_calling", "travel_notice", "foreign_exchange"),
    "close": ("cancel_service", "remove_line", "close_account"),
    "pin": ("voicemail_setup", "sim_pin_locked", "change_pin"),
    "fraud": ("spam_calls", "fraud_report"),
    "orders": ("order_status", "card_not_arrived", "order_cheques"),
    "balance": ("data_usage", "prepaid_refill", "check_balance"),
    "login": ("login_help", "wifi_password", "online_banking_login"),
    "address": ("update_contact", "move_service", "address_change"),
    "rewards": ("loyalty_points", "promo_code", "rewards_points"),
    "appointments": ("tech_visit", "branch_appointment"),
    "locations": ("store_hours", "branch_hours"),
    "business": ("business_account", "business_banking"),
    "ownership": ("account_owner", "joint_account", "estate_settlement", "power_of_attorney"),
    "replacement": ("replace_sim", "replace_damaged_card", "device_repair"),
    "upgrade": ("upgrade_phone", "card_upgrade"),
    "wallet": ("smart_watch", "digital_wallet", "contactless_limit"),
    "limits": ("parental_controls", "credit_limit", "contactless_limit"),
    "transfers": ("port_in", "port_out", "send_money", "transfer_not_received", "recurring_transfer"),
    "privacy": ("privacy_request",),
}

# Far-domain requests: nothing a telecom or a bank handles. Some contain a catalog keyword.
FAR_REQUESTS: tuple[str, ...] = (
    "What's a good beginner running plan to get ready for a 10K in May?",
    "How do I transfer my sourdough starter to a bigger jar without killing it?",
    "Can you suggest a data structure for storing a family tree in Python?",
    "My bike wheel is out of balance and wobbles. How do I true it?",
    "Which métro line do I take to get to the Jean-Talon market?",
    "What's the cancellation policy at the yoga studio on Rue Cartier?",
    "How do I unlock the last level in Castor Quest? I'm stuck on the ice bridge.",
    "Is it okay to deposit grass clippings straight into my compost bin?",
    "How do I freeze fresh blueberries so they don't clump together?",
    "Can you recommend a good card game for four players on a cottage weekend?",
    "What points should I cover in a toast at my brother's wedding?",
    "What's the order of the planets from the sun? My kid has a test tomorrow.",
    "Can you explain the signal flags sailors use on the St. Lawrence?",
    "What should a statement of purpose for a master's program include?",
    "How do I upgrade the firmware on my 3D printer?",
    "What's the fee to get into the Parc du Lac-Castor this summer?",
    "What rewards do kids get in the library's summer reading club?",
    "How do I activate dry yeast for pizza dough?",
    "Which store-bought hummus has the least sodium?",
    "Is there a promo on season passes at Mont-Castor this year?",
    "What's the speed limit on Route 138 near Tadoussac?",
    "How do I block afternoon sun from scorching my seedlings?",
    "What's the best way to open a stuck jar of pickles?",
    "How many hours should a puppy sleep each day?",
    "What's the password for the escape room puzzle in chapter two of the book?",
    "How do I write an email to my landlord about a noisy neighbour?",
    "Can you recommend a podcast about the history of Québec City?",
    "My cat stopped eating her dry food. Should I be worried?",
    "What's the weather looking like in Rimouski this weekend?",
    "How long do I boil maple sap to get syrup?",
    "Which wine goes well with tourtière?",
    "Can you help me write a short poem about a moose in the snow?",
    "How many cups of flour go into a dozen bagels?",
    "Where can I find a knitting pattern for a tuque?",
    "How do I get candle wax out of a tablecloth?",
    "What's a fun rainy-day activity for two kids under six?",
    "Can I use baking soda instead of baking powder in muffins?",
    "What's the difference between a crocodile and an alligator?",
    "How do I stop my tomato plants from splitting after rain?",
    "What's a good stretch for a stiff lower back after shovelling snow?",
    "How do I teach my parrot to say bonjour?",
    "Can you translate 'the bus is late again' into Spanish?",
    "How far apart should I plant garlic cloves in the fall?",
    "What's a nice route for a fall colours drive in Charlevoix?",
    "Can you suggest a name for my new food truck?",
)

NEGATION_TEMPLATES = (
    "I don't want to {p}.",
    "I'm not trying to {p}.",
    "Just to be clear, I'm not asking you to {p}.",
    "No, I do not want to {p}.",
    "This isn't a request to {p}.",
)

TELECOM_ORGS = (
    "Boréal Connect",
    "Cap-Rouge Mobile",
    "Saguenay Sans-Fil",
    "Laurentia Mobilité",
    "Côte-Nord Télécom",
    "Mistral Mobile",
)
BANK_ORGS = (
    "Caisse Boréale",
    "Banque Kamouraska",
    "Caisse du Fjord",
    "Banque Charlevoix",
    "Caisse Haute-Côte",
    "Banque Matapédia",
)
CUSTOMERS = (
    "Mireille Tremblay",
    "Jean-Philippe Bouchard",
    "Nadia Ouellet",
    "Étienne Lavoie",
    "Sofia Rinaldi",
    "Karim Benali",
    "Geneviève Pelletier",
    "Olivier Dufour",
    "Amélie Côté",
    "Thomas Gagné",
    "Fatou Diallo",
    "Marc-André Simard",
    "Lucie Bergeron",
    "Hugo Castonguay",
)
INSTRUCTIONS = (
    "Which intent in the catalog should this customer's request be routed to?",
    "Pick the catalog intent that covers what the customer is asking for.",
    "Route the customer's request: which intent applies?",
    "Which intent label fits the customer's request?",
)
POLICIES = (
    "Route each customer conversation to exactly one intent from the catalog: the intent whose "
    "description covers what the customer is asking for. If no intent in the catalog covers the "
    "request, use `{none}`.",
    "Pick the single catalog intent that matches the customer's actual request. Requests the catalog "
    "does not cover go to `{none}`.",
    "Intent routing: assign the one intent whose description fits the customer's request. When "
    "nothing in the catalog fits, the intent is `{none}`.",
)


# --------------------------------------------------------------------------------------------
# Pool tables (built once)
# --------------------------------------------------------------------------------------------


def _kw_re(keyword: str) -> re.Pattern[str]:
    return re.compile(r"(?<![\w])" + re.escape(keyword.lower()) + r"s?(?![\w])")


@cache
def _pool() -> dict[str, dict[str, Any]]:
    """Pool key -> intent record (domain, aliases, description, keywords, near, neg, requests)."""
    pool: dict[str, dict[str, Any]] = {}
    for domain, rows in (("telecom", TELECOM_ROWS), ("bank", BANK_ROWS)):
        for aliases, description, keywords, near, neg, requests in rows:
            ids = aliases.split()
            pool[ids[0]] = {
                "key": ids[0],
                "domain": domain,
                "aliases": ids,
                "description": description,
                "keywords": keywords.split("|"),
                "near": near.split(),
                "neg": neg,
                "requests": requests,
            }
    all_aliases = [a for rec in pool.values() for a in rec["aliases"]]
    assert len(all_aliases) == len(set(all_aliases)), "intent aliases must be unique"
    assert not set(all_aliases) & set(NONE_IDS), "an alias collides with a fallback id"
    assert all(not a.startswith("aa") and a < "zz" for a in all_aliases)
    conflicts: dict[str, set[str]] = {key: set() for key in pool}
    for a, b in CONFLICTS:
        conflicts[a].add(b)
        conflicts[b].add(a)
    groups: dict[str, set[str]] = {key: set() for key in pool}
    for name, members in GROUPS.items():
        for member in members:
            groups[member].add(name)
    for key, rec in pool.items():
        rec["conflicts"] = sorted(conflicts[key])
        rec["groups"] = sorted(groups[key])
        for other in rec["near"]:
            assert other in pool and pool[other]["domain"] == rec["domain"], (key, other)
            assert other not in conflicts[key], (key, other)
    return pool


def _domain_keys(domain: str) -> list[str]:
    return [key for key, rec in _pool().items() if rec["domain"] == domain]


def _keyword_hits(text: str, keys: list[str]) -> list[str]:
    """Pool keys (from ``keys``) with a keyword appearing as a whole word in ``text``."""
    low = text.lower()
    pool = _pool()
    return [key for key in keys if any(_kw_re(kw).search(low) for kw in pool[key]["keywords"])]


# --------------------------------------------------------------------------------------------
# Placement: choose intents and aliases so the anchor id lands at a given sorted rank
# --------------------------------------------------------------------------------------------


def _place(
    anchor: str,
    required: list[tuple[str, list[str]]],
    free: list[tuple[str, list[str]]],
    n_before: int,
    n_after: int,
    rng: random.Random,
) -> list[tuple[str, str]] | None:
    """Pick ``n_before`` items sorting before ``anchor`` and ``n_after`` after, all of ``required``
    plus some of ``free``; each item is (key, aliases) and gets one alias on its side. Returns
    [(key, alias)] or None when impossible."""

    def sides(aliases: list[str]) -> tuple[bool, bool]:
        return any(a < anchor for a in aliases), any(a > anchor for a in aliases)

    req_b, req_a, req_f = [], [], []
    for item in required:
        b, a = sides(item[1])
        if b and a:
            req_f.append(item)
        elif b:
            req_b.append(item)
        elif a:
            req_a.append(item)
        else:
            return None
    free_b, free_a, free_f = [], [], []
    for item in free:
        b, a = sides(item[1])
        (free_f if b and a else free_b if b else free_a).append(item)

    def fill_ok(nb: int, na: int) -> bool:
        if nb < 0 or na < 0:
            return False
        return max(0, nb - len(free_b)) + max(0, na - len(free_a)) <= len(free_f)

    need_b, need_a = n_before - len(req_b), n_after - len(req_a)
    splits = [k for k in range(len(req_f) + 1) if fill_ok(need_b - k, need_a - (len(req_f) - k))]
    if not splits:
        return None
    k = rng.choice(splits)
    rng.shuffle(req_f)
    before = req_b + req_f[:k]
    after = req_a + req_f[k:]
    nb, na = need_b - k, need_a - (len(req_f) - k)
    lo = max(0, nb - len(free_b))
    hi = min(nb, len(free_f) - max(0, na - len(free_a)))
    t = rng.randint(lo, hi)
    rng.shuffle(free_f)
    flex_b, flex_rest = free_f[:t], free_f[t:]
    before += rng.sample(free_b, nb - t) + flex_b
    s_lo = max(0, na - len(free_a))
    s = rng.randint(s_lo, min(na, len(flex_rest)))
    after += rng.sample(free_a, na - s) + flex_rest[:s]
    out = [(key, rng.choice([a for a in aliases if a < anchor])) for key, aliases in before]
    out += [(key, rng.choice([a for a in aliases if a > anchor])) for key, aliases in after]
    return out


# --------------------------------------------------------------------------------------------
# Trap evaluation (per rendering: the offered set differs between fair and stress)
# --------------------------------------------------------------------------------------------


def _offered(world: dict[str, Any], regime: str) -> list[dict[str, Any]]:
    entries = list(world["intents"])
    if regime == "stress":
        entries += world["extra_intents"]
    return entries


def _fired(world: dict[str, Any], regime: str) -> tuple[list[str], list[str]]:
    """(traps that fire, shape tags) for one rendering."""
    pool = _pool()
    msg = world["message"]
    offered = {e["key"] for e in _offered(world, regime)}
    gold_none = msg["intent"] not in offered
    traps: list[str] = []
    shapes: list[str] = []
    hits = _keyword_hits(msg["request"], list(pool))
    if gold_none:
        if any(key in offered for key in hits):
            traps.append("keyword_overlap_oos")
        elif any(pool[key]["domain"] == world["domain"] for key in hits):
            shapes.append("shape:keyword_overlap_oos")
    elif msg["intent"] in hits:
        shapes.append("shape:keyword_overlap_oos")
    if msg["negated"] is not None:
        if msg["negated"] in offered:
            traps.append("negated_intent_word")
        else:
            shapes.append("shape:negated_intent_word")
    if msg["intent"] is not None:
        near_offered = any(key in offered for key in pool[msg["intent"]]["near"])
        if gold_none and msg["kind"] == "near_oos" and near_offered:
            traps.append("near_domain_oos")
        elif not gold_none and near_offered:
            shapes.append("shape:near_domain_oos")
    return [t for t in TRAPS if t in traps], shapes


def _message_text(msg: dict[str, Any]) -> str:
    if msg["negation"] is None:
        return msg["request"]
    parts = [msg["negation"], msg["request"]] if msg["negation_first"] else [msg["request"], msg["negation"]]
    return " ".join(parts)


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


class _Retry(Exception):
    pass


class OosIntentsGenerator(Generator):
    spec = FamilySpec(
        code="G19",
        name="oos_intents",
        version=1,
        domain="core_skills",
        title="Intent catalogs with an out-of-scope option",
        skills=("intent_routing", "out_of_scope_detection"),
        default_count=150,
    )

    # ---- sampling -----------------------------------------------------------------------

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        kind, neg_role, _control = SCENARIOS[balanced_slot(name, index, len(SCENARIOS), salt="scenario")]
        u = (balanced_slot(name, index, RANK_STRATA, salt="rank") + rng.random()) / RANK_STRATA
        domain = ("telecom", "bank")[balanced_slot(name, index, 2, salt="domain")]
        m_draw = rng.randint(FAIR_MIN_INTENTS, FAIR_MAX_INTENTS)
        for attempt in range(200):
            # The catalog size is not a label; shrink it when no placement fits the rank fraction.
            m = max(FAIR_MIN_INTENTS, m_draw - 3 * (attempt // 20))
            try:
                return self._build(rng, kind, neg_role, domain, u, m)
            except _Retry:
                continue
        raise RuntimeError(f"oos_intents: could not build world {index}")

    def _build(
        self, rng: random.Random, kind: str, neg_role: str, domain: str, u: float, m_draw: int
    ) -> dict[str, Any]:
        pool = _pool()
        keys = _domain_keys(domain)
        required: list[str] = []
        excluded: set[str] = set()
        intent: str | None = None
        negated: str | None = None

        if kind == "far_oos":
            requests = list(FAR_REQUESTS)
            rng.shuffle(requests)
            request = ""
            bait: list[str] = []
            for request in requests:
                bait = _keyword_hits(request, keys)
                if neg_role == "none" or bait:
                    break
            else:
                raise _Retry
            if bait and neg_role == "none":
                excluded |= set(bait)  # a control: no offered intent shares a keyword
            if bait and neg_role != "none":
                required.append(rng.choice(bait))
            if neg_role == "bait_offered":
                negated = rng.choice([k for k in keys if k not in bait])
                required.append(negated)
        else:
            if kind == "in_scope":
                intent = rng.choice(keys)
            else:
                intent = rng.choice([k for k in keys if pool[k]["near"]])
                excluded.add(intent)
            rec = pool[intent]
            request = rng.choice(rec["requests"])
            excluded |= set(rec["conflicts"])
            if kind == "in_scope":
                required.append(intent)
                variant = rng.randrange(3)
                if neg_role == "none" and variant == 1:  # shape: a sibling of the gold is offered
                    required.append(rng.choice(rec["near"]))
                if neg_role == "none" and variant == 2:  # shape: a negated intent nobody offers
                    negated = rng.choice([k for k in keys if k != intent and k not in rec["conflicts"]])
                    excluded.add(negated)
            else:
                near = [k for k in rec["near"] if k not in excluded]
                if not near:
                    raise _Retry
                required += rng.sample(near, rng.randint(1, len(near)))
                # A near-domain request is not a control even when its keywords hit nothing.
            if neg_role == "offered":
                options = [k for k in rec["near"] if k not in excluded and k != intent]
                if not options or rng.random() < 0.4:
                    options = [k for k in keys if k != intent and k not in excluded]
                negated = rng.choice(options)
                if negated not in required:
                    required.append(negated)

        message = {
            "kind": kind,
            "intent": intent,
            "request": request,
            "negation": None
            if negated is None
            else rng.choice(NEGATION_TEMPLATES).format(p=pool[negated]["neg"]),
            "negated": negated,
            "negation_first": rng.random() < 0.6,
        }
        # ---- catalog size and the gold's rank -------------------------------------------
        required = list(dict.fromkeys(required))
        free_keys = [k for k in keys if k not in excluded and k not in required]
        m = max(FAIR_MIN_INTENTS, min(m_draw, len(free_keys) + len(required)))
        n = m + 1
        rank = min(n - 1, int(u * n))
        none_ids = list(NONE_IDS)
        rng.shuffle(none_ids)
        chosen: list[tuple[str, str]] | None = None
        none_id = ""
        if kind == "in_scope":
            assert intent is not None
            gold_aliases = list(pool[intent]["aliases"])
            rng.shuffle(gold_aliases)
            others = [k for k in required if k != intent]
            for gold_alias in gold_aliases:
                for none_id in none_ids:
                    req_items = [(k, pool[k]["aliases"]) for k in others] + [("__none__", [none_id])]
                    free_items = [(k, pool[k]["aliases"]) for k in free_keys]
                    placed = _place(gold_alias, req_items, free_items, rank, n - 1 - rank, rng)
                    if placed is not None:
                        chosen = [(intent, gold_alias)] + [p for p in placed if p[0] != "__none__"]
                        break
                if chosen is not None:
                    break
        else:
            for none_id in none_ids:
                req_items = [(k, pool[k]["aliases"]) for k in required]
                free_items = [(k, pool[k]["aliases"]) for k in free_keys]
                placed = _place(none_id, req_items, free_items, rank, n - 1 - rank, rng)
                if placed is not None:
                    chosen = placed
                    break
        if chosen is None:
            raise _Retry
        rng.shuffle(chosen)
        intents = [{"key": k, "id": a, "description": pool[k]["description"]} for k, a in chosen]

        # ---- stress extras (both domains), never touching the request ---------------------
        named = {k for k in (intent, negated) if k is not None}
        named_groups = {g for k in named for g in pool[k]["groups"]}
        text = _message_text(message)
        hit_keys = set(_keyword_hits(text, list(pool)))
        used = {k for k, _ in chosen}
        blocked = set(excluded) | named | hit_keys
        for k in named:
            blocked |= set(pool[k]["conflicts"])
        extra_pool = [
            k
            for k in pool
            if k not in used
            and k not in blocked
            and not (pool[k]["domain"] != domain and set(pool[k]["groups"]) & named_groups)
        ]
        rng.shuffle(extra_pool)
        target = rng.randint(max(n + 12, 60), STRESS_MAX_OPTIONS)
        extras = extra_pool[: max(0, target - n)]
        extra_intents = [
            {"key": k, "id": rng.choice(pool[k]["aliases"]), "description": pool[k]["description"]}
            for k in extras
        ]

        orgs = (TELECOM_ORGS, BANK_ORGS) if domain == "telecom" else (BANK_ORGS, TELECOM_ORGS)
        return {
            "domain": domain,
            "org": rng.choice(orgs[0]),
            "sister_org": rng.choice(orgs[1]),
            "qid": rng.choice(QIDS),
            "q_style": rng.randrange(len(INSTRUCTIONS)),
            "policy_style": rng.randrange(len(POLICIES)),
            "customer": rng.choice(CUSTOMERS),
            "none_id": none_id,
            "none_description": rng.choice(NONE_DESCRIPTIONS),
            "intents": intents,
            "extra_intents": extra_intents,
            "message": message,
            "surface_seed": rng.randrange(1 << 30),
        }

    # ---- gold ---------------------------------------------------------------------------

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        target = world["message"]["intent"]
        for entry in list(world["intents"]) + list(world["extra_intents"]):
            if target is not None and entry["key"] == target:
                return {world["qid"]: entry["id"]}
        return {world["qid"]: world["none_id"]}

    def explain(self, world: dict[str, Any]) -> str | None:
        msg = world["message"]
        gold = self.solve(world)[world["qid"]]
        neg = f"; the negated '{msg['negated']}' is not the request" if msg["negated"] else ""
        if msg["kind"] == "in_scope":
            return f"The request matches catalog intent `{gold}` ({msg['intent']}){neg}."
        if msg["kind"] == "near_oos":
            return (
                f"The request is a near-domain '{msg['intent']}' need that no catalog intent covers, "
                f"so it goes to `{gold}`{neg}."
            )
        return f"The request is unrelated to the {world['domain']} catalog, so it goes to `{gold}`{neg}."

    # ---- rendering ----------------------------------------------------------------------

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        fair = regime == "fair"
        shared = random.Random(world["surface_seed"])  # identical across regimes
        none_id = world["none_id"]
        msg = world["message"]
        policy = POLICIES[world["policy_style"]].format(none=none_id)
        customer = world["customer"]
        first = customer.split()[0]
        channel = shared.choice(["chat", "web form", "app chat", "SMS", "email"])
        if not fair and channel in ("web form", "email"):
            channel = "web chat"  # the stress state is a live transcript
        month, day = shared.randint(1, 12), shared.randint(1, 28)
        hour, minute = shared.randint(7, 21), shared.randint(0, 59)
        stamp = f"2026-{month:02d}-{day:02d} {hour:02d}:{minute:02d}"
        org = world["org"]

        offered = _offered(world, regime)
        options = [(e["id"], e["description"]) for e in offered] + [(none_id, world["none_description"])]
        rng.shuffle(options)
        criteria = dict(options)
        n_intents = len(offered)

        state: str | dict[str, Any] | list[Any]
        fmt: Format
        if fair:
            text = _message_text(msg)
            fmt = rng.choice(["prose", "json", "email", "table"])
            scope = f"Catalog: {org} customer intents ({n_intents} intents plus the fallback `{none_id}`)."
            if fmt == "prose":
                state = (
                    f"{org} virtual agent, routing step.\n\n{policy}\n{scope}\n\n"
                    f'Customer request ({channel}, {customer}, {stamp}):\n"{text}"'
                )
            elif fmt == "json":
                state = {
                    "assistant": f"{org} virtual agent",
                    "routing_rule": policy,
                    "catalog": {"owner": org, "intents": n_intents, "fallback": none_id},
                    "request": {"channel": channel, "customer": customer, "received": stamp, "text": text},
                }
            elif fmt == "email":
                subject = shared.choice(["Quick question", "Help please", "Question", "Hello", "Need a hand"])
                handle = first.lower().replace("é", "e").replace("è", "e")
                state = (
                    f"Routing rule: {policy}\n{scope}\n\n---\n"
                    f"From: {customer} <{handle}{shared.randint(1, 99)}@example.test>\n"
                    f"Subject: {subject}\nDate: {stamp}\n\n{text}\n\n"
                    f"{shared.choice(['Thanks,', 'Merci,', 'Regards,'])}\n{first}"
                )
            else:
                state = (
                    f"{policy}\n{scope}\n\n| Field | Value |\n|---|---|\n| Channel | {channel} |\n"
                    f"| Customer | {customer} |\n| Received | {stamp} |\n| Request | {text} |"
                )
        else:
            fmt = rng.choice(["messages", "log", "json", "email"])
            scope = (
                f"The catalog is shared by {org} and {world['sister_org']} (one assistant routes for both); "
                f"it has {n_intents} intents plus the fallback `{none_id}`."
            )
            turns = self._turns(world, rng)
            if fmt == "messages":
                state = {
                    "routing_rule": policy,
                    "catalog_note": scope,
                    "session": {"channel": channel, "started": stamp},
                    "transcript": [{"speaker": s, "text": t} for s, t in turns],
                }
            elif fmt == "log":
                lines = [f"# {org} assistant session log", f"# rule: {policy}", f"# {scope}"]
                clock = hour * 3600 + minute * 60
                lines.append(f"[{self._clock(clock)}] SYSTEM: session opened, channel={channel}")
                for speaker, line in turns:
                    clock += rng.randint(4, 70)
                    lines.append(f"[{self._clock(clock)}] {speaker.upper()}: {line}")
                clock += rng.randint(2, 9)
                lines.append(f"[{self._clock(clock)}] SYSTEM: awaiting intent assignment")
                state = "\n".join(lines)
            elif fmt == "json":
                events: list[dict[str, Any]] = [{"type": "system", "detail": f"session opened via {channel}"}]
                for speaker, line in turns:
                    events.append({"type": "turn", "speaker": speaker, "text": line})
                events.append({"type": "system", "detail": "intent pending"})
                state = {
                    "ticket": f"T-{shared.randint(100000, 999999)}",
                    "routing": {"rule": policy, "note": scope},
                    "events": events,
                }
            else:
                customer_lines = [t for s, t in turns if s == "customer"]
                bot_lines = [t for s, t in turns if s == "assistant"]
                state = (
                    f"Routing rule: {policy}\n{scope}\n\n"
                    f"From: {customer}\nTo: support\nSubject: Re: {shared.choice(['your reply', 'my file', 'hello'])}\n\n"
                    + "\n\n".join(customer_lines[1:])
                    + f"\n\n{first}\n\n> On {stamp}, {org} Support wrote:\n> "
                    + "\n> ".join(bot_lines[:2])
                )

        question = {
            "type": "choice",
            "instructions": INSTRUCTIONS[world["q_style"]],
            "criteria": criteria,
        }
        traps, shapes = _fired(world, regime)
        oos = msg["intent"] not in {e["key"] for e in offered}
        difficulty = 1 + int(oos) + len(traps) + int(not fair) + int(fair and n_intents > 30)
        skills = ["negation"] if msg["negation"] else []
        if not fair:
            skills.append("long_catalog")
        tags = [f"domain:{world['domain']}", f"request:{msg['kind']}", f"fallback:{none_id}"]
        tags += [] if traps else shapes
        return Rendered(
            request={"state": state, "questions": {world["qid"]: question}},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            skills=skills,
            control=not traps,
            tags=tags,
        )

    @staticmethod
    def _clock(seconds: int) -> str:
        seconds %= 86400
        return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"

    def _turns(self, world: dict[str, Any], rng: random.Random) -> list[tuple[str, str]]:
        """A short chat transcript; the customer's request (and any negation) is one or two turns."""
        msg = world["message"]
        first = world["customer"].split()[0]
        digits = rng.randint(1000, 9999)
        turns = [
            (
                "assistant",
                rng.choice(
                    [
                        f"Welcome to {world['org']}. How can I help you today?",
                        f"Hi, you've reached {world['org']}'s assistant. What brings you here?",
                        "Hello! I'm the virtual assistant. How can I help?",
                    ]
                ),
            ),
            ("customer", rng.choice(["hi", "Bonjour, hi", "hello?", "Hey there", "Good morning"])),
            (
                "assistant",
                rng.choice(
                    [
                        "Hi! Could you confirm your name and the last four digits on file?",
                        "Hello. Before we start, can I get your name and a reference number?",
                    ]
                ),
            ),
            (
                "customer",
                rng.choice(
                    [
                        f"{world['customer']}, ending {digits}",
                        f"It's {first}. Reference {digits}.",
                        f"{first} here, {digits}",
                    ]
                ),
            ),
            (
                "assistant",
                rng.choice([f"Thanks, {first}. Go ahead.", f"Thank you, {first}. What can I do for you?"]),
            ),
        ]
        if msg["negation"] is None:
            turns.append(("customer", msg["request"]))
        elif rng.random() < 0.5:
            turns.append(("customer", _message_text(msg)))
        else:
            parts = (
                [msg["negation"], msg["request"]]
                if msg["negation_first"]
                else [msg["request"], msg["negation"]]
            )
            turns.append(("customer", parts[0]))
            turns.append(("assistant", rng.choice(["Okay.", "Understood, go on.", "Noted."])))
            turns.append(("customer", parts[1]))
        turns.append(
            (
                "assistant",
                rng.choice(
                    [
                        "One moment while I find the right team.",
                        "Let me route that for you.",
                        "Thanks, I'm checking where this goes.",
                    ]
                ),
            )
        )
        return turns


GENERATOR = OosIntentsGenerator()
