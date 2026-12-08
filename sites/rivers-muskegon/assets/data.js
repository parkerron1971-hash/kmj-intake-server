/* Rivers network data. Anything marked example:true is a stand-in for the church to replace. */
window.RIVERS = (() => {
const HOUSES = {
  muskegon: {
    name:"Muskegon", country:"USA", place:"Michigan, USA", lat:43.234, lon:-86.248, tz:"America/Detroit",
    img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/family.webp?v=4a3837ac41", line:"The sending house. Prayer, the Word and family on East Laketon Avenue.",
    color:"#F4AE3D", ink:"#9C5A00", colorName:"Lake gold", lang:null,
    services:[{dow:0,h:11,m:0,dur:150,label:"Sunday Worship"},{dow:3,h:19,m:0,dur:120,label:"Wednesday Worship"}],
    servicesExample:false, watch:[21,1]
  },
  nairobi: {
    name:"Nairobi", country:"Kenya", place:"Nairobi, Kenya", lat:-1.292, lon:36.822, tz:"Africa/Nairobi",
    img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/nairobi-1.webp?v=dd1b11ef8b", line:"A growing church in the capital, impacting lives through discipleship and outreach.",
    color:"#8F7CF6", ink:"#5B47D6", colorName:"Jacaranda", lang:"sw",
    services:[{dow:0,h:10,m:0,dur:150,label:"Sunday Service"}], servicesExample:true, watch:[9,13]
  },
  maparasha: {
    name:"Maparasha", country:"Kenya", place:"Maasai land, Kenya", lat:-1.95, lon:36.95, tz:"Africa/Nairobi",
    img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/maparasha-1.webp?v=588bea653c", line:"The church without walls, meeting in the bush among the Maasai.",
    color:"#E5484D", ink:"#C0282E", colorName:"Maasai red", lang:"sw",
    services:[{dow:0,h:11,m:0,dur:150,label:"Sunday Gathering"}], servicesExample:true, watch:[13,17]
  },
  malitisa: {
    name:"Malitisa", country:"East Africa", place:"The borderlands", lat:-2.95, lon:37.5, tz:"Africa/Nairobi",
    img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/malitisa-1.webp?v=7e547df7bb", line:"Education, hope and spiritual growth for families at the borderlands.",
    color:"#3FB57A", ink:"#1E7F4F", colorName:"Grassland green", lang:"sw",
    services:[{dow:0,h:10,m:0,dur:150,label:"Sunday Service"}], servicesExample:true, watch:[17,21]
  },
  lahore: {
    name:"Lahore", country:"Pakistan", place:"Punjab, Pakistan", lat:31.549, lon:74.343, tz:"Asia/Karachi",
    img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/lahore-1.webp?v=66661fb3b2", line:"Equipping believers and strengthening families in one of Pakistan's largest cities.",
    color:"#EF6BA0", ink:"#C0336E", colorName:"Lahore rose", lang:"ur",
    services:[{dow:0,h:10,m:0,dur:150,label:"Sunday Service"}], servicesExample:true, watch:[1,5]
  },
  tharparkar: {
    name:"Tharparkar", country:"Pakistan", place:"Sindh, Pakistan", lat:24.74, lon:69.8, tz:"Asia/Karachi",
    img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/thar-2.webp?v=cbec34c33d", line:"Food, water and the Word for desert communities. We are digging wells.",
    color:"#E07B4F", ink:"#B04E22", colorName:"Desert clay", lang:"ur",
    services:[{dow:0,h:9,m:0,dur:150,label:"Sunday Gathering"}], servicesExample:true, watch:[5,9]
  }
};
const ORDER = ["muskegon","nairobi","maparasha","malitisa","lahore","tharparkar"];

/* House page copy in English + a draft translation (needs native-speaker review). */
const LOC = {
  nairobi: {
    hero:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/nairobi-1.webp?v=dd1b11ef8b", heroAlt:"Rivers Nairobi leaders standing together at the front of the church",
    gallery:[["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/nairobi-2.webp?v=07b5c0552b","A musician playing keyboard during worship"],["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/nairobi-3.webp?v=e48f3aef80","The men of Rivers Nairobi gathered together"]],
    en:{ title:["A church in the heart of","Kenya's capital."], lead:"A growing church in the capital, impacting lives through discipleship and outreach.",
         h2:["A place to belong,","believe, and become."],
         body:["At Rivers Nairobi, we believe church is more than a building. It's a family.",
               "Located in the heart of Kenya's capital, we are a thriving community committed to helping people encounter God's presence, grow in their faith, and make a lasting impact in the world around them.",
               "Through uplifting worship, powerful teaching, and genuine relationships, we create an atmosphere where everyone can experience the love and grace of Jesus Christ. No matter who you are or where you come from, there's a place for you here."] },
    sw:{ title:["Kanisa katikati ya","mji mkuu wa Kenya."], lead:"Kanisa linalokua katika mji mkuu, likigusa maisha kupitia ufuasi na huduma kwa jamii.",
         h2:["Mahali pa kuwa sehemu,","kuamini, na kukua."],
         body:["Katika Rivers Nairobi, tunaamini kanisa ni zaidi ya jengo. Ni familia.",
               "Tukiwa katikati ya mji mkuu wa Kenya, sisi ni jumuiya inayostawi iliyojitolea kuwasaidia watu kukutana na uwepo wa Mungu, kukua katika imani yao, na kuleta athari ya kudumu katika ulimwengu unaowazunguka.",
               "Kupitia ibada yenye kuinua, mafundisho yenye nguvu, na mahusiano ya kweli, tunajenga mazingira ambapo kila mtu anaweza kupata upendo na neema ya Yesu Kristo. Haijalishi wewe ni nani au unatoka wapi, kuna nafasi yako hapa."] }
  },
  maparasha: {
    hero:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/maparasha-1.webp?v=588bea653c", heroAlt:"A large Maasai congregation gathered outdoors beneath acacia trees",
    gallery:[["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/maparasha-2.webp?v=c52f6de0d8","A Rivers leader addressing a Maasai gathering"],["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/maparasha-3.webp?v=7957bb3f94","Families and children gathered for the outdoor service"],["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/maparasha-4.webp?v=68d1705814","Leaders greeting Maasai elders"],["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/maparasha-5.webp?v=97b958000a","The congregation standing together under the trees"]],
    en:{ title:["The church","without walls."], lead:"Sharing Christ's love among the Maasai people while honoring their rich culture and traditions.",
         h2:["Church in the bush,","among the Maasai."],
         body:["This is Rivers Maparasha: the church without walls, gathering in the open bush with the Maasai.",
               "We share Christ's love among the Maasai people while honoring their rich culture and traditions."] },
    sw:{ title:["Kanisa","lisilo na kuta."], lead:"Tukishiriki upendo wa Kristo miongoni mwa watu wa Kimaasai huku tukiheshimu utamaduni na desturi zao tajiri.",
         h2:["Kanisa porini,","miongoni mwa Wamaasai."],
         body:["Hii ni Rivers Maparasha: kanisa lisilo na kuta, linalokutana porini pamoja na Wamaasai.",
               "Tunashiriki upendo wa Kristo miongoni mwa watu wa Kimaasai huku tukiheshimu utamaduni na desturi zao tajiri."] }
  },
  malitisa: {
    hero:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/malitisa-1.webp?v=7e547df7bb", heroAlt:"Women of Rivers Malitisa in traditional dress standing together",
    gallery:[["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/malitisa-2.webp?v=819d5cfb65","A woman reading her Bible during a gathering"],["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/malitisa-3.webp?v=69572b62a0","The congregation gathered inside the church"],["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/malitisa-4.webp?v=9084943916","Members of Rivers Malitisa outside the church building"]],
    en:{ title:["Hope at","the borderlands."], lead:"A borderland mission bringing education, hope, and spiritual growth to families.",
         h2:["Education, hope","and spiritual growth."],
         body:["Rivers Malitisa is a borderland mission serving families where resources are few.",
               "We bring education, hope, and spiritual growth, one family at a time."] },
    sw:{ title:["Tumaini","mipakani."], lead:"Huduma ya mipakani inayoleta elimu, tumaini, na ukuaji wa kiroho kwa familia.",
         h2:["Elimu, tumaini","na ukuaji wa kiroho."],
         body:["Rivers Malitisa ni huduma ya mipakani inayohudumia familia mahali ambapo rasilimali ni chache.",
               "Tunaleta elimu, tumaini, na ukuaji wa kiroho, familia moja baada ya nyingine."] }
  },
  lahore: {
    hero:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/lahore-1.webp?v=66661fb3b2", heroAlt:"The Rivers Lahore congregation worshiping with hands raised",
    gallery:[["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/lahore-2.webp?v=0a16c52646","Ministers preaching from the pulpit in Lahore"],["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/lahore-5.webp?v=74e61fa30f","A family in Lahore welcoming the Rivers team at the airport"],["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/lahore-4.webp?v=bb7f0ca051","Ministers praying for a member of the congregation"],["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/lahore-3.webp?v=65688d4d67","Leaders and members of Rivers Lahore"]],
    en:{ title:["Strengthening faith in","the heart of the city."], lead:"Equipping believers and strengthening families in one of Pakistan's largest cities.",
         h2:["A heartfelt welcome","from a family in Lahore."],
         body:["In the heart of Lahore, our mission is to empower believers with the Word of God and to nurture families through faith, fellowship, and practical support.",
               "Through prayer gatherings, discipleship training, and community outreach, we are witnessing lives transformed and homes restored.",
               "The love of Christ continues to shine through every encounter, strengthening hearts, deepening faith, and building a foundation of hope for future generations."] },
    ur:{ title:["شہر کے قلب میں","ایمان کی مضبوطی"], lead:"پاکستان کے سب سے بڑے شہروں میں سے ایک میں ایمانداروں کو تیار کرنا اور خاندانوں کو مضبوط کرنا۔",
         h2:["لاہور کے ایک خاندان کی جانب سے","دلی خوش آمدید"],
         body:["لاہور کے قلب میں ہمارا مشن یہ ہے کہ ایمانداروں کو خدا کے کلام سے بااختیار بنائیں اور ایمان، رفاقت اور عملی مدد کے ذریعے خاندانوں کی پرورش کریں۔",
               "دعائیہ اجتماعات، شاگردیت کی تربیت اور معاشرتی خدمت کے ذریعے ہم زندگیوں کو بدلتے اور گھروں کو بحال ہوتے دیکھ رہے ہیں۔",
               "مسیح کی محبت ہر ملاقات میں چمکتی رہتی ہے، دلوں کو مضبوط کرتی، ایمان کو گہرا کرتی اور آنے والی نسلوں کے لیے امید کی بنیاد رکھتی ہے۔"] }
  },
  tharparkar: {
    hero:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/thar-2.webp?v=cbec34c33d", heroAlt:"Women in bright dress gathering water at a new pump in the Tharparkar desert",
    gallery:[["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/thar-1.webp?v=fc3d336a70","Clean water pouring from a newly dug well"],["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/thar-3.webp?v=f2d9dbf802","Women drawing water from a tank"],["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/thar-4.webp?v=a2231c05fe","Families gathered with water containers and the mission banner"],["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/thar-5.webp?v=06c8091bb9","Volunteers drilling a well"],["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/thar-6.webp?v=6939d8c2f7","Women and children gathered for a meeting"]],
    en:{ title:["Hope in","the desert."], lead:"Serving the most underserved with faith, education, and life-changing resources.",
         h2:["Reaching the tribes","of the desert."],
         body:["In the heart of Tharparkar, one of Pakistan's driest and most remote regions, entire communities live with limited access to clean water, food, and education.",
               "Our mission team is reaching the tribes in the desert with practical help and the message of God's love.",
               "On June 15, 2025, our volunteers traveled across Tharparkar to bring food, clothing, audio Bibles, and water pumps to the families who need them most. We are digging wells in Tharparkar, Pakistan."] },
    ur:{ title:["صحرا میں","امید"], lead:"ایمان، تعلیم اور زندگی بدل دینے والے وسائل کے ساتھ سب سے زیادہ محروم لوگوں کی خدمت۔",
         h2:["صحرا کے قبائل","تک رسائی"],
         body:["تھرپارکر پاکستان کے سب سے خشک اور دور دراز علاقوں میں سے ایک ہے، جہاں پوری پوری بستیاں صاف پانی، خوراک اور تعلیم تک محدود رسائی کے ساتھ زندگی گزارتی ہیں۔",
               "ہماری مشن ٹیم عملی مدد اور خدا کی محبت کے پیغام کے ساتھ صحرا کے قبائل تک پہنچ رہی ہے۔",
               "15 جون 2025 کو ہمارے رضاکاروں نے پورے تھرپارکر کا سفر کیا اور سب سے زیادہ ضرورت مند خاندانوں تک خوراک، کپڑے، آڈیو بائبل اور پانی کے پمپ پہنچائے۔ ہم تھرپارکر، پاکستان میں کنویں کھود رہے ہیں۔"] }
  }
};

/* Interface words on house pages. {h} = house name. */
const UI = {
  en:{ story:"Our story", life:"Life here", network:"The network", support:"Support this house", read:"Read our story", part:"Part of Rivers Global",
       local:"local time", next:"Next gathering", live:"Live now", watch:"Our prayer watch", holding:"Holding the watch now", until:"until",
       starts:"starts", saver:"Data saver", saverOn:"Data saver is on. Photos load when you tap them.", tap:"Tap to load photo",
       storiesFrom:"Stories from Rivers {h}", partOf:"Rivers {h} is part of", family:"a family of six houses.",
       mission:"Every Rivers house shares one mission: to identify, train, equip and develop mature sons and daughters through strong prayer and intercession.",
       hub:"The hub", example:"Example time" , langName:"English" },
  sw:{ story:"Hadithi yetu", life:"Maisha hapa", network:"Mtandao", support:"Saidia nyumba hii", read:"Soma hadithi yetu", part:"Sehemu ya Rivers Global",
       local:"saa za hapa", next:"Mkusanyiko ujao", live:"Moja kwa moja sasa", watch:"Zamu yetu ya maombi", holding:"Wanashika zamu ya maombi sasa", until:"hadi",
       starts:"inaanza", saver:"Okoa data", saverOn:"Okoa data imewashwa. Picha zinapakia unapozigusa.", tap:"Gusa kupakia picha",
       storiesFrom:"Habari kutoka Rivers {h}", partOf:"Rivers {h} ni sehemu ya", family:"familia ya nyumba sita.",
       mission:"Kila nyumba ya Rivers ina utume mmoja: kuwatambua, kuwafundisha, kuwaandaa na kuwakuza wana na binti waliokomaa kupitia maombi na maombezi thabiti.",
       hub:"Kitovu", example:"Muda wa mfano", langName:"Kiswahili" },
  ur:{ story:"ہماری کہانی", life:"یہاں کی زندگی", network:"نیٹ ورک", support:"اس گھر کی مدد کریں", read:"ہماری کہانی پڑھیں", part:"Rivers Global کا حصہ",
       local:"مقامی وقت", next:"اگلا اجتماع", live:"ابھی براہِ راست", watch:"ہمارا دعائیہ پہرہ", holding:"ابھی دعا کا پہرہ دے رہے ہیں", until:"تک",
       starts:"شروع", saver:"ڈیٹا کی بچت", saverOn:"ڈیٹا کی بچت آن ہے۔ تصویریں چھونے پر لوڈ ہوں گی۔", tap:"تصویر لوڈ کرنے کے لیے چھوئیں",
       storiesFrom:"Rivers {h} کی کہانیاں", partOf:"Rivers {h}", family:"چھ گھروں کے خاندان کا حصہ ہے۔",
       mission:"ریورز کا ہر گھر ایک ہی مشن رکھتا ہے: مضبوط دعا اور شفاعت کے ذریعے بالغ بیٹوں اور بیٹیوں کی پہچان، تربیت، تیاری اور نشوونما۔",
       hub:"مرکز", example:"مثالی وقت", langName:"اردو" }
};

/* Stories flow from each house to the hub (and mission stories to Muskegon). Drafted from existing photos. */
const STORIES = [
  {id:"pumps", house:"tharparkar", title:"Water pumps for desert families", img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/thar-4.webp?v=a2231c05fe", date:"June 15, 2025",
   text:"Volunteers crossed Tharparkar with food, clothing, audio Bibles and water pumps for the families who need them most. In one of Pakistan's driest regions, a pump changes what a whole day looks like."},
  {id:"well", house:"tharparkar", title:"A well runs clear", img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/thar-1.webp?v=fc3d336a70", date:null,
   text:"Fresh water pours from one of the wells Rivers is digging in the Tharparkar desert. Every well serves families who used to walk for water."},
  {id:"welcome", house:"lahore", title:"Welcomed with flowers in Lahore", img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/lahore-5.webp?v=74e61fa30f", date:null,
   text:"A family in Lahore met the Rivers team at the airport with garlands and bouquets. Rivers Lahore equips believers and strengthens families in the heart of the city."},
  {id:"acacias", house:"maparasha", title:"Church under the acacias", img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/maparasha-1.webp?v=588bea653c", date:null,
   text:"Rivers Maparasha is the church without walls. The Maasai congregation gathers in the open bush to worship, hear the Word and pray together."},
  {id:"word", house:"malitisa", title:"The Word in her hands", img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/malitisa-2.webp?v=819d5cfb65", date:null,
   text:"At Rivers Malitisa, a borderland mission, education and the Word go together. Families gather to read, learn and grow."},
  {id:"keys", house:"nairobi", title:"Worship in the capital", img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/nairobi-2.webp?v=07b5c0552b", date:null,
   text:"Uplifting worship, powerful teaching and genuine relationships: Rivers Nairobi is a growing family in the heart of Kenya's capital."},
  {id:"hands", house:"lahore", title:"Hands raised in the city", img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/lahore-1.webp?v=66661fb3b2", date:null,
   text:"Prayer gatherings and discipleship training are filling the room at Rivers Lahore, and the church is seeing lives changed and homes restored."},
  {id:"healing", house:"muskegon", title:"Healing Our City", img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/street.webp?v=fc0efa6e62", date:null,
   text:"Rivers Muskegon took worship and the Word outdoors with a street service under the Healing Our City banner."},
  {id:"food", house:"muskegon", title:"Free food and prayer", img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/free-food.webp?v=ed516cb4f3", date:null,
   text:"Outreach on the roadside: free food for anyone who stopped, and prayer for anyone who wanted it."}
];

const VALUES = [
  ["Love","LOVE is the cornerstone of our local assembly. We are adamant about cultivating love in every part of our ministry. God is love, and even our faith in Him works by love."],
  ["Community","COMMUNITY is imperative for the health, vitality and blessing of society. Any body is only as strong as the bond between its people. Community is the foundational core of God's Kingdom, and we are committed to seeing it flourish here."],
  ["Doctrine","DOCTRINE is pivotal to the growth, stability and soundness of the believer. God's Word is the foundation and framework for everyone who will help advance His Kingdom, so we use doctrine as the blueprint for all we do."],
  ["Development","DEVELOPMENT is essential to activating and equipping the believer. Christ spent over three years developing His team, and His disciples were empowered to do the works He did. We want the same results, so we develop, and develop again, those we are called to disciple."],
  ["Prayer","PRAYER in Rivers is not just something we do. It is a position we occupy. Christ, our Great High Priest, forever lives to make intercession, and our assembly was birthed out of a commitment to partner with Him. We have purposed to be His house of prayer for all people."]
];
const BELIEFS = [
  ["The Word of God is the absolute, infallible truth.","John 8:31–32"],
  ["God has given the five-fold ministry gifts to the church for the perfecting of the saints, the work of the ministry, and the edifying of the body of Christ.","Ephesians 4:11–16"],
  ["The Doctrine of Christ is foundational for the Church.","Hebrews 6:1–3"],
  ["God has a divine order for families.","1 Corinthians 11:3"],
  ["Casting out devils is a means of Kingdom advancement.","Luke 11:17–20"],
  ["In body ministry, with each member supplying.","1 Corinthians 12:12–16"],
  ["In the gifts of the Holy Spirit.","1 Corinthians 12:1–11"],
  ["Prayer is one of the primary means for establishing, maintaining and fulfilling God's eternal plan.","Philippians 4:6–7"],
  ["The Church should touch all nations, tribes, kindred and tongues.","Matthew 25:35–40"],
  ["The Church has her inheritance in the nations of the earth.","Psalm 2:8"],
  ["Holiness is God's mandate.","1 Peter 1:15–16"],
  ["In the ministry of psalmists and minstrels.","1 Chronicles 15:16, 22, 28–29 · Ephesians 5:19"],
  ["Giving (tithes, offerings and alms) is a requirement for the Body of Christ.","2 Corinthians 9:6–15"],
  ["The fullness of the Godhead bodily dwells in Jesus Christ.","Colossians 2:9"]
];
const COMMIT = ["Loving people","Being a benevolent people","Upholding the doctrine of Christ","Ministering to the needs of the poor","Team ministry","Family","Developing people of excellence"];
const LIFE = [["fellowship-2","Fellowship dinner"],["picnic","Church picnic"],["street-2","Street service"],["gifts","Gift giveaway"],["dinner","Around the table"],["street","Healing Our City"],["fellowship-1","Family night"],["free-food","Free food & prayer"]];

/* Muskegon's regular gatherings (real, from the church site). */
const GATHER = [
  {name:"Sunday Worship", when:"Sundays", dow:0, h:11, m:0, dur:150, cat:"Worship", where:"Main sanctuary"},
  {name:"Wednesday Worship", when:"Wednesdays", dow:3, h:19, m:0, dur:120, cat:"Worship", where:"Main sanctuary"},
  {name:"Men's Hour of Power Prayer", when:"2nd Saturday", dow:6, nth:[2], h:12, m:0, dur:60, cat:"Prayer", where:"1550 E. Laketon Ave"},
  {name:"Youth On Fire", when:"1st & 3rd Saturdays", dow:6, nth:[1,3], h:13, m:0, dur:120, cat:"Youth", where:"1550 E. Laketon Ave"}
];

const FUNDS = {
  muskegon:[["tithe","Tithes & offerings","The house on Laketon Ave"],["missions","Missions","Kenya & Pakistan"],["wells","Tharparkar wells","Clean water in the desert"],["outreach","Outreach","Feeding our neighbors"]],
  global:[["need","Where it's needed most","Across every house"],["wells","Tharparkar wells","Clean water in the desert"],["teams","Mission teams","Sending and training"]]
};

const PRAYER_CATS = ["Healing","Family","Deliverance","Provision","Salvation for someone","Direction","Thanksgiving","Something else"];
/* Example prayer wall (illustrative, not real requests). */
const WALL = [
  {cat:"Healing", text:"Healing for my mother as she recovers from surgery.", n:14},
  {cat:"Salvation for someone", text:"For my son to come back to the Lord.", n:22},
  {cat:"Provision", text:"A steady job so I can provide for my kids.", n:9},
  {cat:"Family", text:"Peace in our home and patience with each other.", n:17},
  {cat:"Thanksgiving", text:"Thank you, Jesus. One year clean this week.", n:31},
  {cat:"Direction", text:"Wisdom for a big decision about going back to school.", n:6}
];
const STRATEGIES = [
  {t:"Praying the Scriptures", x:"The key to sustaining the fire of the Holy Spirit is praying the scriptures. The Holy Spirit dwells within our innermost man, but we experience Him in the inner man."},
  {t:"Discerning Seducing Spirits", x:"Seduce: lead astray, tempt, lure, bewitch, ensnare, allure, beguile, captivate, draw on, defile, corrupt, pervert or charm. This strategy teaches the believer to recognize enticement into ungodliness and stand against it."},
  {t:"Favor of God", x:"Deuteronomy 33:23. Proclaim the blessing of Naphtali over your life: “satisfied with favour, and full with the blessing of the Lord.”"}
];
const STRATEGY_TITLES = ["Strategies Against Intimidation","Prayers for Releasing the Judgment and Justice of God","Fear of the Lord","Scripture Against Witchcraft"];

/* Wells tracker pins (positions are illustrative; photos are real). */
const WELLS = [
  {x:.2, y:.36, img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/thar-5.webp?v=06c8091bb9", title:"Drilling begins", text:"Volunteers raise the wooden tripod and start drilling by hand."},
  {x:.44, y:.62, img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/thar-1.webp?v=fc3d336a70", title:"Water runs clear", text:"Fresh water pours from a finished well."},
  {x:.62, y:.3, img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/thar-3.webp?v=f2d9dbf802", title:"A tank for the village", text:"Women draw water from a new storage tank."},
  {x:.78, y:.64, img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/thar-4.webp?v=a2231c05fe", title:"Supply day · June 15, 2025", text:"Food, clothing, audio Bibles and water pumps for families who need them most."},
  {x:.33, y:.8, img:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/thar-6.webp?v=6939d8c2f7", title:"Gathering to pray", text:"Women and children gather for teaching and prayer."}
];


/* Short titles + the verse behind each belief (King James Version). Index matches BELIEFS. */
const BELIEF_META = [
  {t:"The Word is truth", v:"If ye continue in my word, then are ye my disciples indeed; and ye shall know the truth, and the truth shall make you free.", r:"John 8:31–32"},
  {t:"The five-fold ministry", v:"And he gave some, apostles; and some, prophets; and some, evangelists; and some, pastors and teachers; for the perfecting of the saints, for the work of the ministry, for the edifying of the body of Christ.", r:"Ephesians 4:11–12"},
  {t:"The Doctrine of Christ", v:"Not laying again the foundation of repentance from dead works, and of faith toward God, of the doctrine of baptisms, and of laying on of hands, and of resurrection of the dead, and of eternal judgment.", r:"Hebrews 6:1–2"},
  {t:"God's order for families", v:"But I would have you know, that the head of every man is Christ; and the head of the woman is the man; and the head of Christ is God.", r:"1 Corinthians 11:3"},
  {t:"Deliverance", v:"But if I with the finger of God cast out devils, no doubt the kingdom of God is come upon you.", r:"Luke 11:20"},
  {t:"Body ministry", v:"For as the body is one, and hath many members, and all the members of that one body, being many, are one body: so also is Christ.", r:"1 Corinthians 12:12"},
  {t:"Gifts of the Spirit", v:"But the manifestation of the Spirit is given to every man to profit withal.", r:"1 Corinthians 12:7"},
  {t:"The power of prayer", v:"Be careful for nothing; but in every thing by prayer and supplication with thanksgiving let your requests be made known unto God.", r:"Philippians 4:6"},
  {t:"To every nation", v:"Inasmuch as ye have done it unto one of the least of these my brethren, ye have done it unto me.", r:"Matthew 25:40"},
  {t:"Our inheritance", v:"Ask of me, and I shall give thee the heathen for thine inheritance, and the uttermost parts of the earth for thy possession.", r:"Psalm 2:8"},
  {t:"Holiness", v:"But as he which hath called you is holy, so be ye holy in all manner of conversation; because it is written, Be ye holy; for I am holy.", r:"1 Peter 1:15–16"},
  {t:"Psalmists and minstrels", v:"Speaking to yourselves in psalms and hymns and spiritual songs, singing and making melody in your heart to the Lord.", r:"Ephesians 5:19"},
  {t:"The grace of giving", v:"Every man according as he purposeth in his heart, so let him give; not grudgingly, or of necessity: for God loveth a cheerful giver.", r:"2 Corinthians 9:7"},
  {t:"The fullness of the Godhead", v:"For in him dwelleth all the fulness of the Godhead bodily.", r:"Colossians 2:9"}
];
const BELIEF_GROUPS = [
  {k:"The Word and the Son", s:"What everything stands on", items:[0, 2, 13, 10]},
  {k:"The Spirit and the Body", s:"How God builds His church", items:[6, 1, 5, 4, 11]},
  {k:"Prayer, family and the nations", s:"How the river flows out", items:[7, 3, 12, 8, 9]}
];
const VALUE_IMG = {Love:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/fellowship-2.webp?v=3310310bae", Community:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/picnic.webp?v=4cc060f90e", Doctrine:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/street.webp?v=fc0efa6e62", Development:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/kids-sing.webp?v=c72c384e00", Prayer:"https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/tambourine.webp?v=38912be0f0"};

const LAND = {"step": 1.5, "latTop": 76, "latBot": -56, "cols": 240, "rows": 88, "bits": "AAAAAAD+4f0HAP7//wcAAAAAAOABAPz/BwDwDgAAAAAAAOAHYmcNAPz//wMAAAAAADAAwP//fxxgAAAAAAAAAPD+8/E/APj//wAAAAAAABzA2f///z/gDwAAAOADAAD+B/f/A/j/fwEAAAAPAADw/////////wMAAPj/7//3z57jB8D/fwCA/w8A//8ZAQAAAAAAAAAD/P///////////////////wMA2AAAAgAAAAAAAAAAwP///////////////////wCADwAAAAAAAAAAAAAAGP7////////5D+AfAD4AgD9///////////////9/QPz//////wcAH8APAAAA4N////////////////9/AP7//////wP0AIAPAAAA+M///////////////+0PAPsb/////wHwAwAEAAAA8J/4////////////f3gCAMAD8P///wPwPwAAAAAwsIf///////////8/AAwAAMACgP///w/gfwAAAABwQMf///////////8fAB8AADAAAP///3/w/wAAAABg4MP///////////8HgA8AAAAAgP7////5/wMAAADMwP3///////////8XAAcAAAAAAPz////7/wcAAADs+f//////////////AAMAAAAAAPj//////wUAAADg/f////////////+/AAEAAAAAAPj/////JwYAAAAA//////////////+/AAAAAAAAAOD/////Hx4AAADg//////////////8fAAAAAAAAAOD/////vxAAAACA//////n////////PAAAAAAAAAOD/////ZwAAAACA//7Pf/z///////9HAAAAAAAAAOD/////EwAAAACAn/0HfPz////////DAQAAAAAAAOD/////AQAAAAD8g+NH8Pj//////3+gAAAAAAAAAOD///9/AAAAAAD8YOz6//n//////z8gAAAAAAAAAOD///8/AAAAAAD8IOD8//H/////fxhgAAAAAAAAAMD///8/AAAAAAD8AEP8//H/////fzkwAAAAAAAAAID///8fAAAAAAAQfwBA/////////zA8AAAAAAAAAID///8PAAAAAADwfwAg/////////xAfAAAAAAAAAAD8//8HAAAAAAD8/wCA/////////8ABAAAAAAAAAAD0//8DAAAAAAD+/+OT/////////4EAAAAAAAAAAADo/48DAAAAAAD+//////7//////wEAAAAAAAAAAADg/wACAAAAAAD///////z//////wEAAAAAAAAAAADQfwAGAAAAAID///8///n//////wAAAAAAAAAAAACgfwAEAAAAAMD///9//+P//////wAAAAAAAAAAAABAfwAAAAAAAOD//////j/g////fwEAAAAAAAAAAAAAfgAHAAAAAOD//////P/A/+//HwEAAAAAAIAAAAAAfDAwAAAAAPD//////X+A/+P/AgAAAAAAAAABAAAA/DiAAQAAAOD/////+T8A/sF/AwAAAAAAAAAAAAAA+B+QCQAAAOD/////8z8A/oB/AAMAAAAAAAAAAAAA4B8AAAAAAOD/////8w8AfoD/AAMAAAAAAAAAAAAAAPwAAAAAAOD/////9wMAHgD+AQEAAAAAAAAAAAAAAPAAAAAAAOD/////7wAAHAD+AQYAAAAAAAAAAAAAAMAAAQAAAOD/////HwAAHAD2AQgAAAAAAAAAAAAAAIDAbwAAAMD/////3wMAGADigAYAAAAAAAAAAAAAAADtfwAAAID//////wMAOAAGQAgAAAAAAAAAAAAAAAD0/wEAAID//////wEAYAAEAA4AAAAAAAAAAAAAAADw/wMAAAD++f///wEAIAAIIAgAAAAAAAAAAAAAAADw/x8AAAAM0P///wAAAAAZcAAAAAAAAAAAAAAAAADw/z8AAAAAwP//fwAAAAAaOAAAAAAAAAAAAAAAAAD4/38AAAAAwP//PwAAAAAcfiAAAAAAAAAAAAAAAAD8/z8AAAAAwP//HwAAAAAcPwAAAAAAAAAAAAAAAAD8//8DAAAAwP//DwAAAAA4voMBAAAAAAAAAAAAAAD4//8PAAAAwP//BwAAAAB4vgE7EAAAAAAAAAAAAAD8//9/AAAAgP//AwAAAABwAAL8IQAAAAAAAAAAAAD8////AQAAAP//AwAAAADAAADymwAAAAAAAAAAAAD4////AQAAAP//AwAAAACABwDwAwIAAAAAAAAAAAD4////AQAAAP//AwAAAAAAQAnABAAAAAAAAAAAAADw////AAAAAP7/BwAAAAAAAAAAGAgAAAAAAAAAAADw//9/AAAAAP7/BwAAAAAAAABFAAAAAAAAAAAAAADg//8/AAAAAP//BwMAAAAAAIDHAAAAAAAAAAAAAADg//8/AAAAAP//hwMAAAAAAPjDAQAA////////////////////////////////////////AAAAAAAAAAAA//8/AAAAAP//4QEAAAAAAP7/AQBAAAAAAAAAAAAA/v8fAAAAAP//4AEAAAAAAP7/AwAAAAAAAAAAAAAA/v8fAAAAAP5/4AAAAAAA4P//BwAAAAAAAAAAAAAA/v8PAAAAAP7/4AAAAAAA8P//DwAAAAAAAAAAAAAA/v8DAAAAAP7/4AAAAAAA8P//HwAAAAAAAAAAAAAA/v8AAAAAAPw/QAAAAAAA8P//PwAAAAAAAAAAAAAA/v8AAAAAAPw/AAAAAAAA8P//PwAAAAAAAAAAAAAA/38AAAAAAPg/AAAAAAAA8P//PwAAAAAAAAAAAAAA/38AAAAAAPgfAAAAAAAA8P//PwAAAAAAAAAAAAAA/z8AAAAAAPAPAAAAAAAA4P//PwAAAAAAAAAAAAAA/x8AAAAAAPAHAAAAAAAA4Af+HwAAAAAAAAAAAAAA/w8AAAAAADAAAAAAAAAA4AD0HwAAAAAAAAAAAACA/wMAAAAAAAAAAAAAAAAAAADgDwAAAAAAAAAAAACA/wMAAAAAAAAAAAAAAAAAAADgDwAQAAAAAAAAAACAfwAAAAAAAAAAAAAAAAAAAAAAAgBwAAAAAAAAAACAPwAAAAAAAAAAAAAAAAAAAAAAAAAgAAAAAAAAAADAHwAAAAAAAAAAAAAAAAAAAAAABgAMAAAAAAAAAACAHwAAAAAAAAAAAAAAAAAAAAAAAgAGAAAAAAAAAADADwAAAAAAAAAAAAAAAAAAAAAAAIADAAAAAAAAAADABwAAAAAAAAAAAAAAAAAAAAAAAAABAAAAAAAAAADADwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADgBwAAAAAAAAAAAABAAAAAAAAAAAAAAAAAAAAAAADAAwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADAhwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACABwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAAAAAAAAAAA"};
return {BELIEF_META, BELIEF_GROUPS, VALUE_IMG, HOUSES, ORDER, LOC, UI, STORIES, VALUES, BELIEFS, COMMIT, LIFE, GATHER, FUNDS, PRAYER_CATS, WALL, STRATEGIES, STRATEGY_TITLES, WELLS, LAND};
})();
