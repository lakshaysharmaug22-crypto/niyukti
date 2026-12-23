"""How Thar's customers write."""

from niyukti.phrasing import Wordings

WARRANTY = Wordings(
    en=[
        "Our {type} has stopped working. Serial number {serial}. Cause: {cause}. Please replace under warranty.",
        "{type} serial {serial} is faulty, {cause}. Kindly arrange warranty replacement.",
        "Warranty claim for {type} {serial}. Problem: {cause}.",
        "The {type} you installed is dead. Serial is {serial}. The technician said {cause}. We want a replacement.",
        "Please check warranty for serial {serial}. The {type} failed because of {cause}.",
        "Need replacement of {type}, S/N {serial}. Reason noted by electrician: {cause}.",
        "There has been no output for a week and the fault is in the {type}. The sticker reads {serial}. Our electrician put it down to {cause}. Will you change it free?",
        "I copied {serial} from the back of the {type}. It gave up on us after {cause}. What are my options under the guarantee?",
        "We were told {cause} is what finished off our {type}, number {serial}. Please send a new one if it is covered.",
    ],
    hi=[
        "Hamara {type} band ho gaya hai, serial {serial}. Wajah: {cause}. Warranty me badal dijiye.",
        "{type} kharab hai sir, S/N {serial}, {cause}. Replacement chahiye.",
        "Serial {serial} ka {type} kaam nahi kar raha. Mistri bola {cause}. Warranty claim karna hai.",
        "Warranty me {type} change karna hai. Number {serial}. Problem {cause}.",
        "Ek hafte se bijli nahi ban rahi, gadbad {type} me hai. Sticker pe {serial} likha hai. Karan {cause} bataya. Free me badlega?",
        "{type} jawab de gaya, {cause}. Peeche {serial} likha hai. Guarantee me aata hai to naya bhej dijiye.",
    ],
)
WARRANTY_NO_REF = Wordings(
    en=[
        "Our {type} has stopped working, {cause}. Please replace under warranty.",
        "{type} is faulty. Reason: {cause}. Need warranty replacement.",
        "Warranty claim for our {type}. Problem: {cause}.",
        "The {type} on our roof gave up after {cause}. Will you change it free?",
    ],
    hi=[
        "Hamara {type} band hai, {cause}. Warranty me badal do.",
        "{type} kharab ho gaya, {cause}. Replacement chahiye.",
        "{type} jawab de gaya, {cause}. Guarantee me naya milega?",
    ],
    held_en=1,
    held_hi=1,
)
PART = Wordings(
    en=[
        "Please send {qty} pcs of {part} to our site in {city}.",
        "We need spare part {part}, quantity {qty}. Location {city}.",
        "Requirement: {part} x {qty}, {city}. Kindly dispatch.",
        "Kindly supply {qty} nos {part} at {city} address.",
        "{part} needed urgently, {qty} pieces, {city}.",
        "Can you dispatch {qty} of {part} to {city}?",
        "Our technician in {city} is waiting for {part}. He needs {qty}. When can it reach him?",
        "Put us down for {qty} of the {part}, delivery to {city} please.",
        "The system in {city} is down until we get {part}. {qty} should be enough. Please help.",
    ],
    hi=[
        "{city} site ke liye {part} {qty} piece bhej dijiye.",
        "{part} chahiye, {qty} nos, {city} me.",
        "Sir {qty} piece {part} urgent bhejo, location {city}.",
        "{city} me {part} ki zarurat hai, quantity {qty}.",
        "Hamara mistri {city} me {part} ka wait kar raha hai, {qty} lagenge. Kab tak aayega?",
        "{city} wala system {part} ke bina band pada hai. {qty} bhijwa dijiye.",
    ],
)
PART_NO_REF = Wordings(
    en=[
        "Please send {qty} pcs of the spare part to our site in {city}.",
        "We need {qty} pieces of the same part as last time. Location {city}.",
        "Kindly dispatch the spare, {qty} nos, {city}.",
        "Our technician in {city} is waiting for the part. He needs {qty}.",
    ],
    hi=[
        "{city} site ke liye part bhej do, {qty} piece.",
        "Wahi part chahiye jo pehle liya tha, {qty} nos, {city}.",
        "Mistri {city} me part ka wait kar raha hai, {qty} lagenge.",
    ],
    held_en=1,
    held_hi=1,
)
VISIT = Wordings(
    en=[
        "Your engineer repaired our system but the same problem is back: {fault}. Serial {serial}. Please send someone.",
        "{fault} again on unit {serial}. Kindly arrange a visit.",
        "The issue of {fault} has come back. S/N {serial}. Please visit.",
        "Unit {serial}: {fault} is still happening after the repair. Send technician.",
        "We are facing {fault} once more. Serial number {serial}. This should be free as it was just repaired.",
        "Need a technician for {serial}, problem {fault}.",
        "I thought {fault} was fixed for good, but here we are again with {serial}. When can your person come?",
        "Not happy. {fault} has returned on {serial} and we should not have to pay twice.",
        "Whatever was done to {serial} last time has not held. We see {fault} again. Please come and look.",
    ],
    hi=[
        "Repair ke baad bhi wahi problem hai: {fault}. Serial {serial}. Kisi ko bhejiye.",
        "{serial} me phir se {fault} aa raha hai. Technician bhej do.",
        "Sir {fault} ki dikkat wapas aa gayi, S/N {serial}. Visit chahiye.",
        "{fault} phir ho gaya, unit {serial}. Free me theek karna chahiye.",
        "Pichli baar jo kiya tha wo tika nahi, {serial} me phir {fault} hai. Aake dekh lijiye.",
        "Do baar paisa nahi denge, {serial} pe {fault} dobara aa gaya hai. Kab aaoge?",
    ],
)
VISIT_NO_REF = Wordings(
    en=[
        "Your engineer repaired our system but the same problem is back: {fault}. Please send someone.",
        "{fault} again. Kindly arrange a visit.",
        "We are facing {fault} once more. Please send a technician.",
        "I thought {fault} was fixed for good, but it has returned. When can your person come?",
    ],
    hi=[
        "Repair ke baad bhi {fault} aa raha hai. Kisi ko bhejiye.",
        "Phir se {fault} ho gaya. Technician bhej do.",
        "{fault} dobara aa gaya hai, kab aaoge?",
    ],
    held_en=1,
    held_hi=1,
)
