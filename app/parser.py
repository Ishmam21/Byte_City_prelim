"""Local compiler for the spoken comparisons, catalog quantities and groups."""
import re

from .features import CATALOG, EVENT, OUT

# Keep the more specific natural-language names before their component nouns.
NAMES = [
    ("counterparty.mins_since_beneficiary_add", r"(?:minutes|time|since|ago).*beneficiar|beneficiar.*(?:minutes|ago)"),
    ("counterparty.first_seen_days", r"days.*(?:first paid|first payment|first seen)|first paid.*days"),
    ("counterparty.confirmed_fraud", r"(?:payee|counterparty).*confirm.*fraud|confirmed fraudulent payee|analysts.*confirm|confirm.*fraudster"),
    ("counterparty.is_new", r"new payee|payee.*(?:never paid|new to|\bnew\b)|never paid.*payee"),
    ("txn.amount_pct_of_monthly_avg", r"percent|percentage|as a %"),
    ("txn.geo_is_home", r"(?:matches|equals|at|in|same as).*home (?:city|district|location)|geo is home|(?:from|is|at|in|outside|away from) (?:the customer.s|their|his|her) (?:own )?(?:home|usual) (?:city|district|place|location|area)|(?:from|at) home\b"),
    ("txn.hour", r"dhaka.*hour|hour.*dhaka|local hour|\bhour\b|o.clock"),
    ("account.balance", r"balance|available funds|could still spend"),
    ("f.last_out_memo", r"(?:last|latest|most recent).*(?:transfer.*cash|outgoing).*memo|memo.*(?:transfer.*cash|outgoing)"),
    ("f.last_memo", r"(?:last|latest|most recent).*memo|memo.*(?:latest|last|most recent)"),
    ("f.last_reset_method", r"(?:last|latest|most recent).*reset.*(?:method|done by|by qlit|through|via|using)|method.*(?:latest|last|most recent).*reset"),
    ("f.new_device", r"(?:latest|last|most recent).*new device|new device.*(?:latest|last|most recent).*change"),
    ("event.customer.age_band", r"age band|aged\b"),
    ("event.customer.account_age_days", r"account age|days.*account.*open|account.*days old|account.*opened|opened.*days"),
    ("event.customer.last_active_days", r"last active|inactive|not been active|been silent|dormant|no activity"),
    ("event.customer.avg_monthly_out", r"monthly.*(?:outgoing|average)|average monthly"),
    ("event.customer.home_geo", r"home (?:city|district|location)"),
    ("event.customer.segment", r"segment|\b(?:elderly|salaried|students?|expat family|business customer|general customer)\b"),
    ("event.beneficiary.account_id", r"beneficiary.*account|saved payee.*account"),
    ("event.beneficiary.name", r"beneficiary.*name|saved payee.*name"),
    ("event.beneficiary.bank", r"beneficiary.*bank|saved payee.*bank"),
    ("event.old_device_id", r"old device|previous device|device before the change"),
    ("event.new_device_id", r"device after the change"),
    ("event.counterparty.bank", r"payee.s bank|payee bank"),
    ("event.counterparty.name", r"payee.s name|payee name"),
    ("event.counterparty.account_id", r"payee.s account|payee account"),
    ("event.merchant.category", r"merchant.*category|merchant sells"),
    ("event.merchant.country", r"merchant.*country"),
    ("event.merchant.id", r"merchant.*(?:id|identifier)"),
    ("event.biller_category", r"bill(?:er)?.*(?:category|kind|type|is for)|kind of bill"),
    ("event.entry_mode", r"entry mode|point of sale|\bonline\b|\bpos\b"),
    ("event.rail", r"rail|sent by|via (?:npsb|rtgs|beftn)"),
    ("event.counterparty.first_seen", r"date.*first paid|first.seen date"),
    ("event.device_id", r"(?:current |payment.s )?device (?:used|identifier|id)"),
    ("event.agent_id", r"(?:mfs |cash.out )?agent(?: identifier| id| who paid)"),
    ("event.card_id", r"card (?:used|identifier|id)"),
    ("event.customer.id", r"customer.s (?:identifier|id)|customer identifier"),
    ("event.account_id", r"(?:source|own) account|account (?:identifier|id)"),
    ("event.source_country", r"remittance.*(?:country|came from)|country.*remittance"),
    ("event.old_device_id", r"old device|previous device"),
    ("event.new_device_id", r"new device"),
    ("event.method", r"reset method|method.*reset"),
    ("event.source", r"salary source|who paid the salary|salary payer"),
    ("event.ref_seq", r"referenced seq|\bseq(?:uence)?\b.*verdict|verdict.*\bseq(?:uence)?\b|earlier event.s seq|seq of the earlier"),
    ("event.verdict", r"analyst.s verdict|verdict"),
    ("event.success", r"login succeeded|login worked|login success"),
    ("event.beneficiary.account_id", r"beneficiary.*account|saved payee.*account"),
    ("event.beneficiary.name", r"beneficiary.*name|saved payee.*name"),
    ("event.beneficiary.bank", r"beneficiary.*bank|saved payee.*bank"),
    ("event.amount", r"\bamount\b"), ("event.memo", r"\bmemo\b"),
    ("event.geo", r"location|city|district|\bplace\b|where (?:it|this)|made (?:from|in)"),
]
TYPES = {"TRANSFER":r"transfer", "LOGIN":r"log[ -]?in|logg?ed in", "CARD_TXN":r"card (?:payment|transaction|charge)",
         "BILL_PAY":r"bill payment|\bbills\b|paid.*\bbill", "MFS_CASHOUT":r"cash(?:ed|es|ing)?[ -]?out"}
SINCE = [("sim_swap",r"sim.*swap"),("device_change",r"device.*chang|chang\w* (?:the |their )?device|(?:to|onto) a new device|switched device"),("reset",r"password.*reset|reset.*password|\breset\b"),
         ("fail",r"fail.*log|log.*fail|unsuccessful log"),("login",r"successful log|logged in successfully"),
         ("out",r"outgoing payment"),("login",r"logg?ed in|log[ -]?in")]
NUMBER = r"(?<!\w)-?\d+(?!\w)"
PREFIX = {"at least":"gte", "more than":"gt", "at most":"lte", "no more than":"lte","less than":"lt"}
ENUMS = {"at a point of sale":"POS","point of sale":"POS","aged 60 or more":"60+",
         "expat family":"EXPAT_FAMILY","students":"STUDENT","expatriate families":"EXPAT_FAMILY","expatriate family":"EXPAT_FAMILY","expat families":"EXPAT_FAMILY","elderly customers":"ELDERLY", **{v.lower():v for v in
         "NPSB BEFTN RTGS INTERNAL POS ONLINE STUDENT SALARIED BUSINESS ELDERLY GENERAL FRAUD LEGIT".split()}}


OTHER_TYPES = {"ANALYST_VERDICT":r"analyst verdict","SIM_SWAP":r"sim swap","DEVICE_CHANGE":r"device change",
               "PASSWORD_RESET":r"password reset","BENEFICIARY_ADD":r"beneficiary add","SALARY_CREDIT":r"salary credit",
               "REMITTANCE_IN":r"(?:incoming )?remittance"}
AGE = r"aged (\d+) to (\d+)|aged (\d+)-(\d+)|\b(18-25|26-35|36-45|46-59)\b|aged 60 or more|\b60\+"


def aggregate(s, window):
    kinds = {kind for kind, pattern in TYPES.items() if re.search(pattern,s)}
    if "outgoing payment" in s:
        kinds = OUT
    distinct = re.search(r"different|distinct|unique",s)
    op = "distinct" if distinct else "max" if re.search(r"largest|maximum|biggest|highest",s) else "sum" if re.search(r"\bsum\b|total|combined|add(?:s|ed)? up|altogether|in all\b",s) or ("taka" in s and not re.search(r"\b100 (?:taka )?or[ _]less|(?:at most|no more than) 100\b|\b10000\b",s)) else "count"
    current = bool(re.search(r"includ(?:es?|ing|ed) (?:the |this )?(?:current|payment|one|event|transfer)|(?:current|this) (?:event|payment|one|transfer) (?:also |too )?(?:counts|included|counted)|counting this|with this one|this one included",s)) and not re.search(r"not (?:counting|including)|exclud",s)
    where = ""
    if re.search(r"fail|unsuccessful|success.*false",s):
        where = "failed"
    elif "10000" in s and "device" in s:
        where = "amount>=10000"
    elif re.search(r"(?:at most|no more than) 100\b|\b100 (?:taka )?or[ _]less",s):
        where = "amount<=100"
    elif re.search(r"new payee|never paid|first.seen.*null",s):
        where = "new payee"
    candidates = [(k,v) for k,v in CATALOG.items() if v.window == window and set(v.types) == kinds
                  and v.op == op and v.current == current and v.where == where]
    key = next((key for pattern,key in [(r"same payee","counterparty.account_id"),(r"same device","device_id"),
               (r"same customer","customer.id"),(r"same account","account_id"),(r"same card","card_id")]
               if re.search(pattern,s)),None)
    if not key and len(candidates) > 1:
        key = next((key for pattern,key in [(r"\bdevice (?:has|was|saw|had)|(?:on|from|by|this|that) (?:this |the )?device\b(?!s)","device_id"),
                   (r"\bcard\b","card_id"),(r"payee","counterparty.account_id"),(r"customer|they|their","customer.id"),
                   (r"account","account_id")] if re.search(pattern,s)),None)
    if key and any(v.key == key for k,v in candidates):
        candidates = [(k,v) for k,v in candidates if v.key == key]
    if any(word in s for word in ("different devices","distinct devices","unique devices")):
        candidates = [(k,v) for k,v in candidates if v.field == "device_id"]
    return candidates[0][0] if len(candidates) == 1 else "unsupported"


def fact(s):
    window = re.search(r"(?:in|during|over|within|across) the (?:(?:last|past|preceding|previous|prior) )?(\d+)[ -]minutes?|(?:last|past|preceding|previous|prior) (\d+)[ -]minutes?|(\d+)[ -]minutes? (?:before|leading up|prior)",s)
    if window:
        return aggregate(s,int(window[1] or window[2] or window[3]))
    if re.search(r"since|ago|minutes.*(?:after|elapsed)",s):
        for suffix, pattern in SINCE:
            if re.search(pattern,s):
                return "f.mins_since_" + suffix
    if re.search(r"\bevent type\b|type of (?:the |this )?event|\bthe event is (?:a|an)\b|(?:it.s|it is|this is) (?:a |an )?(?:analyst verdict|login|sim swap|device change|password reset|beneficiary add|salary credit|incoming remittance|mfs )?(?:transfer|card payment|bill payment|cash.out)",s) and not re.search(r"payee|amount|rail",s):
        return "event.type"
    for name, pattern in NAMES:
        if re.search(pattern,s):
            return name
    for name in sorted(EVENT,key=len,reverse=True):
        words = name[6:].replace("."," ").replace("_"," ")
        if re.search(r"\b"+words+r"\b",s):
            return name
    return "unsupported"


def condition(text):
    literals = []
    def mask(match):
        literals.append(match[1])
        return f" qlit{len(literals)-1} "
    s = re.sub(r'"([^"]*)"',mask,text).lower().replace("’","'")
    s = " ".join(s.replace(";", ",").split())
    def age(match):
        lo, hi = match[1] or match[3], match[2] or match[4]
        literals.append(match[5] or (f"{lo}-{hi}" if lo else "60+"))
        return f"aged qlit{len(literals)-1}"
    s = re.sub(AGE, age, s)
    s = re.sub(r",\s*((?:in|during|over) the (?:last |past )?\d+[ -]minutes? before this (?:one|event|payment|transfer))\s*,", r" \1", s)
    intro = re.search(r"\b(?:if|when|whenever|provided that)\b",s)
    if not intro:
        raise ValueError("expected condition introduction")
    s = s[intro.end():]
    s = re.split(r"(?:,?\s+(?:then\s+)?(?:approve|hold|decline) it\b|\.\s*(?:once that matches|and (?:keep|don't)|keep checking|don't check))",s,maxsplit=1)[0]
    # Event-kind glosses and lists of quoted values can contain logical words.
    s = re.sub(r"\([^()]*(?:transfer|cash-out|payment)[^()]*\)", " ", s)
    s = re.sub(r"(qlit\d+)\s*,?\s*(?:and|or|,)\s*(?=qlit\d+)",r"\1 ",s)
    s = re.sub(r",?\s*and on top of both of those\s*", " and ", s)
    s = re.sub(r",\s*((?:not )?(?:counting|including|excluding|with) (?:this|the current) (?:one|event|payment|transfer)(?: too| as well)?)\s*,?", r" \1 ", s)
    s = re.sub(r"\b(?:three|two|four) things(?: come together)?\s*:", "all of these: ", s)
    s = re.sub(r",? which is (?:always|never) (?:true|false)", "", s)
    # A catalog description may spell out the four outgoing event kinds inline.
    s = re.sub(r"transfers?,? (?:mfs )?cash[ -]outs?,? card payments?,? (?:and|or) bill payments?", "outgoing payments", s)
    kind_word = r"(?:transfers?|(?:mfs )?cash[ -]outs?|card payments?|bill payments?|logins?)"
    s = re.sub(r"\b(" + kind_word + r") (?:or|and) (?=" + kind_word + r"\b)", r"\1 plus ", s)
    s = re.sub(r"[, .]*(?:and )?(?:don.t check any further rules|keep checking the rest)\.?$", "", s)
    s = s.strip(" .,")
    # Protect numeric comparators before splitting on logical conjunctions.
    s = re.sub(r"\bor (more|less)\b",r"or_\1",s)
    def value(token):
        if token.startswith("qlit"):
            return literals[int(token[4:])]
        if re.fullmatch(NUMBER,token):
            return int(token)
        return {"true":True,"false":False,"null":None}.get(token, ENUMS.get(token,token))
    def atom(part):
        name = fact(part)
        op, val = None, None
        if "is missing" in part or "missing or null" in part:
            op = "is_missing"
        elif re.search(r"contains any|one of|none of|\bcontains (?=qlit)",part):
            match = re.search(r"contains any|none of|one of|\bcontains (?=qlit)",part)
            op = {"contains any":"contains_any","none of":"not_in","one of":"in"}.get(match[0],"contains_any")
            val = [value(t) for t in re.findall(r"qlit\d+|"+NUMBER+r"|\b(?:true|false|null|"+"|".join(ENUMS)+r")\b",part[match.end():])]
        elif name == "event.customer.age_band" and "aged 60 or_more" in part:
            op,val = "eq","60+"
        else:
            # Window and historical filter numbers describe the fact itself.
            comparisons = []
            for m in re.finditer(r"(no more than|at most|at least|more than|less than) ("+NUMBER+r")|("+NUMBER+r")(?: (?:taka|minutes?|times|days?|percent|%))?(?: ago)? or_(more|less)",part):
                comparisons.append((PREFIX[m[1]] if m[1] else {"more":"gte","less":"lte"}[m[4]],int(m[2] or m[3])))
            if not comparisons and re.search(r"or_(?:more|less)",part):
                bare = re.findall(NUMBER, re.sub(r"\d+[ -]minutes? before|(?:the|last|past) \d+[ -]minutes?|qlit\d+", " ", part))
                if len(bare) == 1:
                    comparisons.append(("gte" if "or_more" in part else "lte", int(bare[0])))
            if comparisons:
                if len(comparisons)>1 and name in CATALOG and CATALOG[name].where in ("amount>=10000","amount<=100"):
                    filt = ("gte",10000) if CATALOG[name].where == "amount>=10000" else ("lte",100)
                    if filt in comparisons:
                        comparisons.remove(filt)
                if len(comparisons)!=1:
                    raise ValueError("ambiguous threshold")
                op,val = comparisons[0]
            else:
                rhs = re.split(r"\b(?:equal to|equals|other than|is)\b",part)[-1].strip()
                tokens = re.findall(r"qlit\d+|"+NUMBER+r"|\b(?:true|false|null)\b",rhs)
                op = "neq" if re.search(r"not equal|other than|\bis not (?=qlit|-?\d|true\b|false\b|null\b)",part) else "eq"
                if name == "event.type" and any(re.search(pattern,rhs) for pattern in OTHER_TYPES.values()):
                    val = next(k for k,pattern in OTHER_TYPES.items() if re.search(pattern,rhs))
                elif name == "event.type" and any(re.search(pattern,rhs) for pattern in TYPES.values()):
                    val = next(k for k,pattern in TYPES.items() if re.search(pattern,rhs))
                elif name == "event.customer.age_band" and re.search(r"\b(?:18-25|26-35|36-45|46-59|60\+)($|\s)",rhs):
                    val = re.search(r"18-25|26-35|36-45|46-59|60\+",rhs)[0]
                elif tokens:
                    val = value(tokens[-1])
                elif any(re.search(r"\b"+e+r"\b",part) for e in ENUMS):
                    val = next(v for e,v in ENUMS.items() if re.search(r"\b"+e+r"\b",part))
                elif name in ("counterparty.is_new","counterparty.confirmed_fraud","txn.geo_is_home"):
                    val = not re.search(r"\bnot\b|n't|\bnever been\b|outside|away from|different from|other than|false",part) if name != "counterparty.is_new" else not re.search(r"\bnot (?:a )?new\b|false|paid before(?! )|already paid",part) or bool(re.search(r"never paid|not paid",part))
                else:
                    raise ValueError("unrecognized comparison")
        return dict(fact=name,op=op,value=val)

    # Prefix groups consume their own children before the surrounding group resumes.
    s = s.replace("missing or null","missing").replace("ignoring case:", " ").replace("ignoring case,", " ")
    s = re.sub(r",\s*(?=(?:and|or)\b)", " ", s)
    s = re.sub(r",\s*(?=qlit\d+)", " ", s)
    literal_word = r"(?:qlit\d+|-?\d+|true|false|null|" + "|".join(ENUMS) + r")"
    s = re.sub(r"(?<=\w)\s*(?:,\s*(?:and |or )?| and | or )(?=" + literal_word + r"\b)", " ", s)
    s = re.sub(r"(?<=\w)\s*(?:,\s*(?:and |or )?| and | or )(?=aged qlit\d+)", " ", s)
    tokens = [t.strip(" .:") for t in re.split(r"\s*(,|\band\b|\bor\b)\s*",s) if t.strip(" .:")]
    pos = 0
    def parse(depth=1):
        nonlocal pos
        if pos >= len(tokens) or depth > 5:
            raise ValueError("invalid condition depth or missing child")
        head = tokens[pos]
        for prefix,kind in [("it is not the case that","not"),("both","all"),("either","any"),
                            ("all of these","all"),("any one of these","any")]:
            if head.startswith(prefix+" ") or head.startswith(prefix+":"):
                tokens[pos] = head[len(prefix):].strip(" :")
                first = parse(depth+1)
                if kind == "not":
                    return {"not":first}
                children = [first]
                while pos < len(tokens) and tokens[pos] in (",","and" if kind=="all" else "or"):
                    pos += 1
                    children.append(parse(depth+1))
                    if prefix in ("both","either"):
                        break
                if len(children)<2:
                    raise ValueError("missing group child")
                return {kind:children}
        pos += 1
        if "empty list of conditions" in head:
            return {"all" if "all" in head else "any":[]}
        return atom(head)
    first = parse()
    children = [first]
    kind = None
    while pos < len(tokens):
        connector = tokens[pos]
        pos += 1
        next_kind = "any" if connector=="or" else "all"
        if kind and next_kind != kind:
            raise ValueError("ambiguous ungrouped condition")
        kind = next_kind
        children.append(parse())
    return {kind:children} if kind else first
