"""How Devdar's customers write."""

from niyukti.phrasing import Wordings

SHORT = Wordings(
    en=[
        "We have received short quantity against invoice {invoice}. {item}: {qty} strips are missing. Please issue a credit note.",
        "invoice {invoice} - {item} short by {qty} strips. need credit note",
        "Against {invoice}, {qty} strips of {item} were not in the carton when we opened it. Kindly adjust the amount.",
        "Your delivery against invoice {invoice} is short. We counted twice and {qty} strips of {item} are less.",
        "{item} received less by {qty} strips, bill no {invoice}. Please check and give credit.",
        "Requesting credit for shortage: {invoice}, {item}, {qty} strips.",
        "The boy who took delivery signed without checking. Later we found {qty} strips of {item} short in bill {invoice}. Please pass credit.",
        "There is a difference between bill {invoice} and actual goods. {item} is short, {qty} strips.",
        "The count for {item} does not match what you billed on {invoice}. We are {qty} strips down and would like that amount back.",
        "Could you look into {invoice}? The carton had {qty} fewer strips of {item} than the bill says.",
        "{qty} strips. That is how much {item} we did not get in the consignment billed under {invoice}. Credit please.",
    ],
    hi=[
        "invoice {invoice} me {item} ki {qty} strip kam aayi hai, credit note bana dijiye.",
        "bill {invoice} ka maal check kiya, {item} {qty} strip short hai. credit chahiye.",
        "{item} ki {qty} strips nahi mili, bill number {invoice}. Paisa adjust kar do.",
        "Maal kam aaya hai sir. {invoice}, {item}, {qty} strip. Credit note bhej dijiye.",
        "Ginti ki to {item} me {qty} strip ka farak nikla, {invoice} wale bill me. Isko settle kar dijiye.",
        "{invoice} wali delivery me {qty} patte {item} ke kam the. Amount wapas chahiye.",
    ],
)
SHORT_NO_REF = Wordings(
    en=[
        "{item} was short by {qty} strips in the last delivery. Please issue a credit note.",
        "We got {qty} strips less of {item}. Need credit.",
        "Shortage of {qty} strips in {item}. Kindly adjust.",
        "The latest consignment had {qty} fewer strips of {item} than billed. Please sort out the amount.",
    ],
    hi=[
        "{item} ki {qty} strip kam aayi hai pichli delivery me, credit note bana do.",
        "Is baar {item} {qty} strip kam mila. Credit chahiye.",
        "Pichle maal me {item} ke {qty} patte kam nikle, adjust kar dijiye.",
    ],
    held_en=1,
    held_hi=1,
)
EXPIRY = Wordings(
    en=[
        "We want to return {qty} strips of {item}, batch {batch}, supplied on invoice {invoice}. Please arrange credit.",
        "Expiry return: {item}, batch {batch}, {qty} strips, invoice {invoice}.",
        "{item} batch {batch} is not moving and expiry is an issue. {qty} strips from bill {invoice}. Please take it back.",
        "Kindly accept return of {qty} strips {item} (batch {batch}). Original invoice {invoice}.",
        "Please collect expiry stock from our shop. {item}, {batch}, {qty} strips, billed on {invoice}.",
        "Need credit for expiry goods. Bill {invoice}, {item}, batch no {batch}, quantity {qty} strips.",
        "While checking our racks we found {qty} strips of {item} with batch {batch}, bought on {invoice}. We would like to send them back for expiry.",
        "I have {qty} strips of {item} from {invoice} that I cannot sell because of the expiry date. The batch is {batch}. What credit will I get?",
        "Date problem on {item}, batch {batch}. It came with {invoice} and {qty} strips are left with us. Please credit.",
        "Can you take back batch {batch} of {item}? We hold {qty} strips from {invoice} and the expiry makes them unsaleable.",
    ],
    hi=[
        "{item} batch {batch} ki {qty} strip expiry return karni hai, bill {invoice}. Credit de dijiye.",
        "Expiry ka maal wapas lena hai. {item}, {batch}, {qty} strip, invoice {invoice}.",
        "{invoice} me jo {item} aaya tha, batch {batch}, uski {qty} strip expiry me ja rahi hai. Return le lo.",
        "{qty} strip {item} expiry wali padi hai, batch {batch}, bill {invoice}. Wapas le lijiye.",
        "Rack me {item} ke {qty} patte pade hai, date ka issue hai. Batch {batch}, {invoice} se liya tha. Credit mil jayega?",
        "Ye maal ab bik nahi payega: {item}, batch {batch}, {qty} strip, {invoice}. Expiry return kar dijiye.",
    ],
)
LICENCE = Wordings(
    en=[
        "Our order {order} is on hold because of drug licence. We have renewed it. Please release the order.",
        "Please release order {order}. Licence papers are already submitted.",
        "Order {order} is stuck, your system says licence hold. Licence is renewed, kindly process.",
        "Why is {order} not dispatched? We have given the licence copy already.",
        "Requesting release of order {order} held for licence.",
        "Licence renewal is done from our side. Please clear {order}, stock is finishing.",
        "Patients are waiting and {order} still shows blocked for the drug licence. The renewal has been completed, please let it go out.",
        "{order} has not moved since you flagged our licence. That is sorted now. When will it ship?",
        "Could someone remove the block on {order}? The licence matter has been taken care of.",
    ],
    hi=[
        "order {order} licence ki wajah se ruka hua hai, licence renew ho gaya hai. Release kar dijiye.",
        "{order} hold pe hai. Licence ke kagaz de diye hain, maal bhej do.",
        "Sir {order} kab niklega? Licence renew karwa liya hai.",
        "Licence ka kaam ho gaya, {order} clear kar do please.",
        "Dukaan me stock khatam ho raha hai aur {order} licence me atka hai. Renewal ho chuka hai, chhod dijiye.",
        "{order} pe se block hata dijiye, licence wala mamla nipat gaya hai.",
    ],
)
LICENCE_NO_REF = Wordings(
    en=[
        "Our order is on licence hold. We have renewed the licence, please release it.",
        "Please release our pending order, licence is renewed.",
        "Your team has blocked our order for licence. It is renewed now. Kindly dispatch.",
        "The licence is sorted out. When will our blocked order ship?",
    ],
    hi=[
        "hamara order licence me ruka hai, renew ho gaya hai, release kar do.",
        "Licence renew ho gaya sir, order bhej dijiye.",
        "Order pe se licence wala block hata dijiye, renewal ho chuka hai.",
    ],
    held_en=1,
    held_hi=1,
)
