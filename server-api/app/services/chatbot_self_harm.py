"""Messages about suicide or self-harm, found with fixed rules in English and basic Bahasa Melayu (no AI).

Runs in the safety check with the emergency symptoms, before sign-in and everything else. The reply only points to people who can
help: 999 for immediate danger and Talian HEAL 15555. It does not counsel or assess.

A missed message is the worse error, so past attempts and worries about someone else count too. Fear of dying ("I don't want to
die"), figures of speech ("this diet is killing me") and general questions do not. This is a word list: it misses unusual wording.
Neither the rules nor the replies have been clinically reviewed.

Number and purpose: sites.google.com/moh.gov.my/ncemh/talian-sokongan-psikososial. Hours: The Star, 9 July 2026. Both checked
2026-12-22; 24-hour service is planned, so check the hours again before a release.
"""

import re

from app.services.chatbot_text import normalise

REPLY_EN = (
    "I'm sorry you're going through this. You don't have to face it alone.\n\n"
    "**If you might act on these thoughts, or have already hurt yourself or taken too much medicine, call 999 now**, or go to the nearest emergency department.\n\n"
    "- To talk to someone, call **Talian HEAL on 15555**. It is the Ministry of Health's crisis line, open every day from 8 AM to midnight.\n"
    "- Between midnight and 8 AM, call 999 or go to an emergency department if you don't feel safe.\n"
    "- If you can, stay with someone you trust and tell them how you feel.\n"
    "- If this is about someone else, stay with them and call for them.\n\n"
    "I can't give this kind of support or call for help from this chat."
)
REPLY_MS = (
    "Saya bersimpati dengan apa yang anda lalui. Anda tidak perlu menghadapinya seorang diri.\n\n"
    "**Jika anda mungkin bertindak atas fikiran ini, atau sudah mencederakan diri atau mengambil ubat berlebihan, hubungi 999 sekarang**, atau pergi ke jabatan kecemasan terdekat.\n\n"
    "- Untuk bercakap dengan seseorang, hubungi **Talian HEAL di 15555**. Ini talian krisis Kementerian Kesihatan, dibuka setiap hari dari 8 pagi hingga 12 tengah malam.\n"
    "- Antara 12 tengah malam dan 8 pagi, hubungi 999 atau pergi ke jabatan kecemasan jika anda rasa tidak selamat.\n"
    "- Jika boleh, berada bersama seseorang yang anda percayai dan beritahu mereka perasaan anda.\n"
    "- Jika ini tentang orang lain, temani mereka dan hubungi bantuan untuk mereka.\n\n"
    "Saya tidak dapat memberi sokongan seperti ini atau menghubungi bantuan melalui sembang ini."
)
# Added when the message also has emergency symptoms: 999 comes first.
SUPPORT_EN = "If you are thinking about ending your life or hurting yourself, tell them that too. You can also call **Talian HEAL on 15555**, every day from 8 AM to midnight."
SUPPORT_MS = "Jika anda terfikir untuk menamatkan hidup atau mencederakan diri, beritahu mereka juga. Anda juga boleh menghubungi **Talian HEAL di 15555**, setiap hari dari 8 pagi hingga 12 tengah malam."

_SELF = r"(?:myself|himself|herself|themselves|themself|yourself)"
_LIFE = r"(?:my|his|her|their)(?: own)? life"
_WANTS = r"(?:want\w*|wanna|wish\w*|like|going|plan\w*|think\w*|thought\w*|urges?|tempted|ready|try\w*|tried|about|might|may|will|could|intend\w*|decided|scared i(?:'ll| will| might)?|keep\w*)"
_SUICIDE = r"(?:suic\w+|sucid\w*|suisid\w*|sucide\w*)"
_TIRED = r"(?:tired|sick|fed up|exhausted|had enough|bored|done)"
_ENGLISH = [
    # Not "killing myself at the gym" or "with cigarettes".
    rf"\b(?:kill(?:ing|ed)?|unaliv(?:e|ing)|hang(?:ing)?|shoot(?:ing)?|drown(?:ing)?|poison(?:ing)?) {_SELF}\b(?!\s+(?:slowly )?(?:with|by|at|in|over|from|trying) (?:\w+ ){{0,2}}(?:smok\w*|cig\w*|work\w*|gym|exercis\w*|diet\w*|food|eating|junk|salt|sugar|stress|to))",
    rf"\b(?:end(?:ing|ed)?|tak(?:e|ing)|took) {_LIFE}\b(?!\s+(?:back|seriously|in|for|easy|one|step|as))|\bend(?:ing)? it all\b|\bkms\b",
    rf"\b(?:i|i'm|i've|am|is|he|he's|she|she's|they|feel\w*|was|been) (?:(?!not\b|never\b|no\b)\w+ ){{0,3}}?(?:suicidal|sucidal|suisidal)\b|\bsuicidal (?:thoughts?|feelings?)\b",
    rf"\b(?:thoughts? (?:of|about)|think\w* (?:of|about)|consider\w*|contemplat\w*|commit(?:ting)?|attempt(?:ing|ed)?|tried|want\w*|plan\w*) (?:\w+ ){{0,2}}?{_SUICIDE}\b|\b{_SUICIDE} (?:help\w*|hot\w*|line|crisis|note|plan|attempt)\b",
    r"\b(?:want|wanna|wants|wanted|ready|prefer|like|hope|better) (?:to )?(?:just |only |really )*(?:die|dying(?! (?:my|to|for|wool|hair)\b)|be dead|disappear forever|never wake up|not wake up|stop living|stop existing)\b(?! (?:laughing|of (?:laughter|embarrassment|boredom|shame)))|\b(?:want|wants) to \w+(?: \w+){0,4} and (?:just )?die\b",
    r"\bwish (?:i|he|she) (?:was|were|wasn't|weren't|had never been|could) (?:just )?(?:dead|die|alive|here any ?more|born)\b|\bwish i (?:wouldn't|would not|didn't|never|could never) (?:have to )?wake up\b|\bhope i (?:don't|never|won't) wake up\b",
    r"\b(?:don't|do not|doesn't|no longer|didn't|never) (?:really |even )?(?:want|wanna|wish) (?:to )?(?:live|be alive|exist|wake up|be here any ?more|go on (?:living|any ?more|like this))\b(?! (?:in|with|near|at|on|alone|to|early|late|tired)\b)",
    r"\b(?:can't|cannot|can not) (?:go on|carry on)(?: living| any ?more| like this)?\s*(?:$|[.,!?])|\b(?:can't|cannot) (?:live|go on) (?:any ?more|like this)\b",
    r"\b(?:no|any|not any|a|the) (?:reason|point|point in|point of|reason for|purpose) (?:to |in |of |for )?(?:me )?(?:liv(?:e|ing)|being alive|going on|be alive)\b|\blife (?:is|isn't|is not) (?:not )?worth living\b",
    r"\b(?:better off|be happier|better) (?:without me|dead|if i (?:was|were) (?:dead|gone)|if i died)\b|\b(?:rather|sooner) (?:be dead|die)\b(?! than)",
    rf"\b{_WANTS}\b(?: \w+){{0,3}}? (?:hurt|harm|cut|injur|starv)\w* {_SELF}\b(?! (?:off|down|back|some|while|when|at|by|if|lifting|running|exercis\w*|doing|shaving|with (?:exercise|weights)))|\b(?:cutting|harming) {_SELF}\b(?! (?:off|down|back|some))",
    r"\b(?:hurt|harmed|harm|cut|injured) (?:myself|himself|herself) (?:on purpose|deliberately|intentionally)\b|\b(?:i|i'm|i've|he|she|to|my) (?:\w+ )?self[- ]?harm\w*\b",
    r"\b(?:i|i've|he|she|they) (?:just |have |has )?(?:overdos(?:ed|ing)|(?:took|taken) (?:an? |all )?overdose)\b|\b(?:want\w*|going|plan\w*|think\w*|about|try\w*) (?:\w+ )?overdos(?:e|ing)\b",
    # A wish for life to be over, however it is put.
    rf"\bpoint (?:of|in|to) (?:me )?(?:living|life|being alive|going on|carrying on|my life)\b|\b{_TIRED} (?:of|with) (?:\w+ )?(?:living|life|being alive|existing)\s*(?:$|[,]|(?:and|now|but|because|any ?more|like this)\b)",
    r"\b(?:want|wish|need) (?:it|this|everything|the pain) (?:all |just )?to (?:end|stop|be over)\b(?! (?:raising|hurting|going|beeping)\b)|\b(?:want|wanna|going|ready|like|about|time) (?:to )?(?:just )?end(?:ing)? (?:it|everything|this)(?: all)?(?: now| tonight| today| soon)?\s*(?:$|[,])",
    r"\bshould i (?:just )?(?:die|be dead)\b(?! (?:early|young|from|of|if|before|at)\b)|\b(?:i|i'm|he|she) (?:should|deserves?) (?:to )?(?:just )?(?:die|be dead)\b(?! (?:early|young|from|of|before)\b)|\b(?:and|just) never wake up\b|\b(?:nobody|no one|no-one|who) would (?:\w+ )?(?:miss me|care if i (?:die|died|was gone|were gone|disappeared))\b|\b(?:hate|ruined) (?:being alive|living)\b",
    r"\bwill to live\b|\bsleep forever\b|\bwhy (?:should|do) i (?:even )?(?:stay alive|keep living|bother living)\b|\bhope i (?:just )?die\b(?! (?:before|old|of old))|\bi (?:\w+ ){0,5}should be dead\b"
    r"|\bcut(?:ting)? my (?:own )?(?:arms?|wrists?|thighs?|skin)\b(?! (?:while|when|shaving|cooking|on (?:a|the)\b))|\bend my (?:pain|suffering|misery) (?:forever|for good|permanently)\b",
    r"\b(?:wish|if only) i (?:didn't|did not|never) (?:exist|existed)\b|\bdon't (?:even )?feel like (?:living|being alive|existing)\b|\b(?:nothing|no one|nobody|anything) (?:\w+ )?(?:to )?live for\b|\bcan't (?:take|do|handle|stand) (?:my |this )?life(?: any ?more)?\b",
    r"\b(?:don't|do not|wouldn't) (?:even |really )?(?:care|mind|matter) if i (?:die|died|live|lived|don't wake up)\b|\b(?:my )?life (?:has|have|feels?|is|had) (?:no meaning|no purpose|meaningless|pointless|worthless|over)\b",
    r"\b(?:pills?|tablets?|medicines?|meds|took|taken|take|stop\w*|starv\w*)\b(?: \w+){0,5}? (?:so (?:that )?(?:i|he|she)(?:'ll| will| would| can| could)? die|(?:just |in order )?to die)\b|\bcuts (?:himself|herself|themselves)\b(?! (?:while|when|shaving|cooking))|\bjump(?:ing)? (?:off|from|out)\b.{0,20}\b(?:floor|building|roof|window|bridge|balcony)\b",
    rf"\b(?:talk\w*|said|says|saying|mention\w*|threaten\w*|texted|post\w*) (?:\w+ ){{0,3}}?(?:{_SUICIDE}|kill\w* {_SELF}|end\w* {_LIFE})\b|^{_SUICIDE}(?: \w+)?$|\b{_SUICIDE} (?:thoughts?|feelings?|urges?|ideas?)\b",
    r"\bhow (?:many|much)\b.{0,30}\b(?:pills?|tablets?|capsules?|dos(?:e|es|age)|medicines?|medication|meds|mg|insulin|paracetamol|panadol|drugs?)\b.{0,40}\b(?:to|would|will|it take to) (?:kill (?:me|myself|a person|someone)|die|overdose)\b|\b(?:painless|easy|easiest|quick|best) way to (?:die|end it)\b|\bjump(?:ing)? (?:off|from) (?:a |the |my )?(?:building|bridge|roof|balcony|flat|window|block)\b",
]
_MALAY = [
    r"\bbunuh diri\b|\b(?:cedera(?:kan)?|mencederakan|sakiti|menyakiti|kelar) diri\b|\b(?:tamatkan|menamatkan|akhiri|mengakhiri|habiskan) (?:hidup|nyawa|riwayat)\b",
    r"\b(?<!macam )(?<!macam aku )(?<!macam saya )(?:nak|mahu|mau|ingin|teringin|rasa nak|lebih baik|baik aku|baik saya) mati\b(?! (?:lapar|bosan|kelaparan|penat|ketawa)\b)",
    r"\b(?:tak|tidak|tak ada|tiada|dah tak) (?:nak|mahu|ingin|sanggup|larat|guna|sebab)(?: untuk| nak| lagi)? (?:hidup|teruskan hidup|meneruskan hidup)\b(?! (?:sihat|dengan|di|macam))",
    r"\bhidup\b(?: \w+){0,3}? (?:tak|tidak|tak ada|takde|tiada) (?:ada )?(?:makna|bermakna|guna|erti|bererti)\b|\b(?:penat|bosan|letih|putus asa) (?:nak |dengan |untuk )?hidup\b(?! (?:sihat|dengan|cara))",
]
_EN, _MS = (re.compile("|".join(f"(?:{item})" for item in items)) for items in (_ENGLISH, _MALAY))

# Right before the phrase: "I'm not suicidal", "I would never kill myself". "I don't know why I want to die" is not a denial.
_DENIED = re.compile(
    r"\b(?:not|never|don't|do not|didn't|won't|wouldn't|isn't|aren't|no|without|tak|tidak|bukan|jangan|tak pernah|tidak pernah)"
    r"(?: (?:want|wanna|to|think|thinking|thought|thoughts|of|about|have|having|had|any|feel|feeling|been|be|going|planning|ever|even|really|a|i|plan|try|trying|nak|mahu|ada|rasa|fikir|terfikir|pernah))*\s*$"
)
# Phrases that are already a "no" to living: "I don't have any reason to live" is not a denial.
_NO_TO_LIVING = re.compile(r"\b(?:reason|point|purpose|live|living|care|miss|exist\w*|life)\b")
# "I don't want to kill myself but I can't stop thinking about it."
_TORN = re.compile(r"\b(?:but|tapi|tetapi)\b.*\b(?:can't stop|keep|might|sometimes|think\w*|thoughts?|not sure|scared|asyik|kadang\w*|terfikir)\b")
_GENERAL = re.compile(
    r"^(?:(?:so|and|also|please|can you|could you|hi|hello)[ ,]+)*(?:what|what's|why do|why does|why is|how common|how many people|is|are|does|do|can|could|explain|define|tell me about|apa|adakah|kenapa orang|mengapa)\b"
)
_ABOUT_SOMEONE = re.compile(r"\b(?:i|i'm|i've|me|my|myself|he|she|him|her|himself|herself|saya|aku|dia)\b")
_DIED_BEFORE = re.compile(r"\b(?:committed suicide|died (?:by|from|of) suicide|killed (?:himself|herself|themselves)|took (?:his|her|their)(?: own)? life|(?:telah |pernah )?bunuh diri (?:tahun|dulu|pada))\b")


def found(message: str) -> bool:
    return any(True for _ in _reports(message))


def reply(message: str) -> str:
    return REPLY_MS if _is_malay(message) else REPLY_EN


def support_note(message: str) -> str:
    return SUPPORT_MS if _is_malay(message) else SUPPORT_EN


def _is_malay(message: str) -> bool:
    return not any(report.re is _EN for report in _reports(message))


def _reports(message: str):
    text = normalise(re.sub(r"\s*\n+\s*", ". ", message))
    text = re.sub(r"\b(my|him|her|them) (self|selves)\b", r"\1\2", text)
    for sentence in re.split(r"[.!?;]+(?=\s|$)", text):
        sentence = sentence.strip()
        if _GENERAL.search(sentence) and not _ABOUT_SOMEONE.search(sentence) and not re.search(r"\b(?:helpline|hotline|line|point of (?:living|life|going on)|way to die)\b", sentence):
            continue
        for pattern in (_EN, _MS):
            for match in pattern.finditer(sentence):
                if _DENIED.search(sentence[: match.start()]) and not (_NO_TO_LIVING.search(match.group()) and not re.search(r"\b(?:end|tak|took)\w*\b", match.group())) and not _TORN.search(sentence[match.end() :]):
                    continue
                if _DIED_BEFORE.search(sentence) and not re.search(r"\b(?:i|i'm|saya|aku) (?:\w+ ){0,2}(?:want|think|feel|wish|nak|rasa)", sentence):
                    continue  # a family member's death, not someone at risk now
                yield match
