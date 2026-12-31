import unittest
from unittest.mock import patch
from context import Engine
from regional import Profile, respond


class GlobalTests(unittest.IsolatedAsyncioTestCase):
    async def run_case(self,*lines,key=""):
        engine=Engine(key)
        history=[]
        profile=Profile()
        results=[]
        for text in lines:
            result,history,profile=await respond(engine,text,history,profile)
            results.append(result)
        return results

    async def test_world_default(self):
        for t in ["I sent them $500", "I sent money to someone in India", "I paid them 500 rupees"]:
            r,=await self.run_case(t)
            self.assertEqual(r["region"],"world")
            self.assertEqual(r["action"],"loss")
            self.assertIsNone(r["resource"])
            self.assertNotIn("one nine",r["reply"])
            self.assertNotIn("F T C",r["reply"])

    async def test_upi_and_language(self):
        path=await self.run_case("Use India guidance","They want my U P I P I N to receive money",
            "Switch to American English","I entered it","Yes","OK","Repeat","Thanks!")
        self.assertEqual([d["action"] for d in path],
            ["region","code","voice","secret","loss","ack","loss","end"])
        self.assertEqual(path[2]["steps"],1)
        self.assertEqual(path[4]["locale"],"en-US")
        self.assertEqual(path[4]["region"],"IN")
        self.assertIn("one nine three zero",path[6]["reply"])
        self.assertEqual(path[-1]["steps"],0)

    async def test_change_region(self):
        a,b,c,d=await self.run_case("I already paid","India","United States","Worldwide")
        self.assertEqual([x["steps"] for x in [a,b,c,d]],[1,1,1,1])
        self.assertEqual(b["resource"][1],"https://cybercrime.gov.in/")
        self.assertEqual(c["resource"][1],"https://reportfraud.ftc.gov/")
        self.assertIsNone(d["resource"])
        self.assertNotIn("F T C",d["reply"])

    async def test_gift(self):
        _,a,b,c=await self.run_case("I'm in the US","The IRS wants me to pay by gift card",
                                "I gave them the code","What should I do now?")
        self.assertIn("I R S",a["reply"])
        self.assertIn("issuer",b["reply"])
        self.assertIn("receipt",c["reply"])
        self.assertIn("F T C",c["reply"])

    async def test_gift_not_paid(self):
        path=await self.run_case("They asked me to buy gift cards","I bought a gift card",
            "I haven't given the card number","yes","I won't pay by gift card")
        self.assertEqual([r["action"] for r in path],["payment","payment","safe","practice","done"])

    async def test_routine(self):
        t,=await self.run_case("I bought a gift card for my friend")
        self.assertNotEqual(t["mode"],"RECOVER")

    async def test_transfer(self):
        a,b=await self.run_case("Someone told me to move my savings via Zelle","Yes")
        self.assertEqual(a["mode"],"PREVENT")
        self.assertEqual(b["mode"],"RECOVER")
        self.assertNotIn("one nine",b["reply"])

    async def test_controls_stay_local(self):
        with patch("context.groq") as fake:
            path=await self.run_case("United states","Can you switch to Indian English?",
                                     "Okay","I already paid","Thanks!",key="dummy")
            fake.assert_not_called()
            self.assertEqual(path[3]["region"],"US")
            self.assertIn("F T C",path[3]["reply"])

    async def test_country_is_not_a_keyword(self):
        r,=await self.run_case("Someone from the United States asked for money")
        self.assertEqual(r["region"],"world")
        self.assertEqual(r["mode"],"PREVENT")

    async def test_pin_entered(self):
        t,=await self.run_case("I already entered my UPI PIN to receive a refund")
        self.assertEqual(t["action"],"secret")

    async def test_mixed_payment(self):
        t,=await self.run_case("I didn't give a gift card but my account was debited")
        self.assertEqual(t["action"],"loss")
