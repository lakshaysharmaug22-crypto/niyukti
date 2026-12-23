"""How Konkan's customers write."""

from niyukti.phrasing import Wordings

TEMP = Wordings(
    en=[
        "Goods under {lr} reached us warm. We suspect the temperature was not maintained. Please refund the freight.",
        "Temperature issue on {lr}. Material was soft at the time of unloading. Need refund.",
        "{lr}: the reefer was not cold enough during the trip. We are claiming compensation.",
        "We want to raise a temperature claim for {lr}. Kindly check your data logger.",
        "Our quality person rejected the load on {lr} because of temperature. Please settle the freight.",
        "Please check the temperature records for {lr} and process our claim.",
        "Cooling failed on {lr} as per our receiving team. What refund will we get?",
        "When we opened the doors for {lr} the boxes were sweating. We do not think it stayed cold on the way and want our money back.",
        "Our receiving probe showed a high reading for consignment {lr}. Did the cooling stop somewhere? We expect a settlement.",
        "{lr} did not stay at the agreed temperature, going by the state of the cartons. Please work out what you owe us.",
    ],
    hi=[
        "{lr} ka maal garam pahucha hai, temperature maintain nahi hua. Freight refund kar dijiye.",
        "{lr} me temperature ka problem tha. Claim process karo please.",
        "Sir {lr} wali gaadi me cooling theek nahi thi. Refund chahiye.",
        "Maal kharab aaya hai temperature ki wajah se, {lr}. Compensation dijiye.",
        "Gaadi ka darwaza khola to {lr} ke dabbe geele the, thandak nahi thi raaste me. Paisa wapas chahiye.",
        "{lr} ka logger check kijiye, hume lagta hai cooling beech me band hui thi. Settlement kar dijiye.",
    ],
)
TEMP_NO_REF = Wordings(
    en=[
        "Yesterday's load reached us warm. Please refund the freight.",
        "We want to raise a temperature claim for our last consignment.",
        "The reefer was not cold on the last trip. Need compensation.",
        "The boxes were sweating when your truck was unloaded. We want our money back.",
    ],
    hi=[
        "Kal wali gaadi me maal garam tha. Refund kar dijiye.",
        "Pichli gaadi me cooling theek nahi thi, claim karna hai.",
        "Last trip me thandak nahi thi, paisa wapas chahiye.",
    ],
    held_en=1,
    held_hi=1,
)
WAITING = Wordings(
    en=[
        "You have charged Rs {billed} waiting charges on {lr}. This is not correct, please reverse it.",
        "Waiting charge on {lr} is wrong. Billed Rs {billed}. Kindly recheck.",
        "We do not agree with the detention of Rs {billed} on {lr}. Please check gate timings.",
        "{lr}: detention billed {billed}. Our dock was free. Please refund.",
        "Please review the detention amount on {lr}. Rs {billed} looks too high.",
        "Dispute for waiting charges, {lr}, amount Rs {billed}.",
        "Your bill for {lr} has Rs {billed} for the truck standing at our gate. By our register that is not right, so please correct it.",
        "I am holding payment for {lr} until someone explains the Rs {billed} added for waiting.",
        "How did you arrive at Rs {billed} for the halt on {lr}? Kindly return whatever is extra.",
    ],
    hi=[
        "{lr} pe Rs {billed} waiting charge laga diya hai, ye galat hai. Wapas kar dijiye.",
        "{lr} ka detention {billed} kaise aaya? Gate timing check karo.",
        "Detention charge zyada lagaya hai, {lr}, Rs {billed}. Theek kar dijiye.",
        "Humne gaadi time pe khali ki thi, phir bhi {lr} pe {billed} detention. Refund karo.",
        "{lr} ke bill me gaadi khadi rehne ka {billed} joda hai, hamare register se match nahi karta. Sahi kar dijiye.",
        "Rs {billed} kis baat ka? {lr} ki gaadi zyada der ruki hi nahi. Jo extra hai wapas karein.",
    ],
)
WAITING_NO_REF = Wordings(
    en=[
        "Waiting charges of Rs {billed} are wrong. Please reverse.",
        "Please review the detention amount of Rs {billed} in our last bill.",
        "We dispute the waiting charge of Rs {billed}.",
        "Your last bill has Rs {billed} for the truck standing at our gate. Please correct it.",
    ],
    hi=[
        "Rs {billed} detention galat lagaya hai, wapas karo.",
        "Pichle bill me {billed} waiting charge kyu hai? Check karo.",
        "Gaadi khadi rehne ka {billed} joda hai, sahi kar dijiye.",
    ],
    held_en=1,
    held_hi=1,
)
POD = Wordings(
    en=[
        "Please share POD for {lr}. Our payment is stuck because of this.",
        "POD copy required for {lr}.",
        "We have not received proof of delivery for {lr}. Kindly send.",
        "Accounts team is asking for the signed POD of {lr}. Please arrange.",
        "Kindly mail the delivery receipt for {lr}.",
        "POD pending: {lr}. Please send today.",
        "To clear your invoice we need the signed and stamped copy for {lr}. Can you send it across?",
        "Our auditor wants evidence that {lr} was handed over. Please forward the acknowledgement.",
        "Do you have the receiver's signature for {lr}? We need a copy.",
    ],
    hi=[
        "{lr} ka POD bhej dijiye, payment ruka hua hai.",
        "{lr} ka POD nahi mila abhi tak. Please bhejo.",
        "Sir {lr} ki signed copy chahiye accounts ke liye.",
        "POD chahiye {lr} ka, jaldi bhej do.",
        "{lr} ki delivery ka sabut chahiye, receiver ke sign wali copy bhej dijiye.",
        "Bill clear karna hai, {lr} ki stamp wali receipt mil jayegi kya?",
    ],
)
POD_NO_REF = Wordings(
    en=[
        "Please share the POD for our last consignment.",
        "We have not received proof of delivery. Kindly send.",
        "POD copy required urgently for our load.",
        "We need the receiver's signed copy to clear your bill. Can you send it?",
    ],
    hi=[
        "POD bhej dijiye sir, payment ruka hai.",
        "Pichle load ka POD nahi mila.",
        "Receiver ke sign wali copy chahiye, bhej dijiye.",
    ],
    held_en=1,
    held_hi=1,
)
