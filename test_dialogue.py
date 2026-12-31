import unittest
from dialogue import Engine, Profile, turn, evaluate, display_text

class Dialog(unittest.IsolatedAsyncioTestCase):
    async def run_case(self,*lines):
        history,profile,drill=[],Profile(),''
        engine=Engine()
        replies=[]
        for line in lines:
            out,history,profile,drill=await turn(engine,line,history,profile,drill)
            replies.append(out)
        return replies

    async def test_check_then(self):
        for plan in ['ok ill check then','Okay, I’ll check then.',"I'll verify it myself","okay I'll check"]:
            results=await self.run_case('They asked for a code','no',plan,'ok bye')
            self.assertEqual([r['action'] for r in results],['code','safe','ack','end'])

    async def test_practice_context(self):
        for example,word in [('They asked for my OTP','code'),('They want a job registration fee','interview'),
                             ('They want me to share my screen','screen')]:
            results=await self.run_case(example,'No.','Yes.')
            self.assertIn(word,results[-1]['reply'])

    async def test_recovery_over_practice(self):
        for line in ['I already shared my screen.','I shared my OTP.','I sent them money.']:
            out=await self.run_case('practice',line)
            self.assertEqual(out[-1]['mode'],'RECOVER',line)

    async def test_uncertain_yes(self):
        result=await self.run_case('They asked me for an OTP','know','yes')
        self.assertEqual(result[-1]['action'],'secret')

    async def test_screen_declined(self):
        out=await self.run_case('They wanted me to share my screen','No, thank you.')
        self.assertEqual(out[-1]['action'],'safe')

    async def test_change_instruction(self):
        result=await self.run_case('They wanted my OTP','no','yes','repeat','no thank you')
        self.assertIn('code',result[-2]['reply'])
        self.assertTrue(result[-1]['finished'])

    def test_unsafe_does_not_pass(self):
        for words in ['no i will hang up and call my bank at the number you gave me',
                      'no i will pay and hang up and check myself']:
            self.assertFalse(evaluate(words)[2])

    def test_privacy(self):
        self.assertTrue(display_text("My code is four five six seven").startswith('[Hidden'))

    async def test_remote_disclosures(self):
        cases=['I gave them access to my phone','I shared it','Yes, I started sharing']
        for line in cases:
            rows=await self.run_case('They wanted to see my screen and asked me to share my screen',line,'no','ok bye')
            self.assertEqual([x['action'] for x in rows],['remote','access','secure','end'])

    async def test_no_thanks_then_loss(self):
        rows=await self.run_case('They asked for my code','No thanks, but I sent them money.')
        self.assertEqual(rows[-1]['action'],'loss')

    async def test_gift_pressure(self):
        for denial in ["They are insisting that I give, but I didn't give it to them.",
                       "I actually didn't give it to them. Can't you understand? I didn't give.",
                       "I didn't give the gift card number to them."]:
            rows=await self.run_case('The IRS wants gift card numbers',denial,'yes')
            self.assertEqual(rows[1]['action'],'safe')
            self.assertIn('practice',rows[1]['reply'])
            self.assertIn('gift cards',rows[2]['reply'])

    async def test_gift_contradiction(self):
        for ending in ['I gave them the code','I shared the PIN','I sent money']:
            rows=await self.run_case('The IRS asked for a gift card number', "I didn't give it to them but "+ending)
            self.assertEqual(rows[-1]['mode'],'RECOVER')

    async def test_practice_farewell(self):
        for line in ["I'm going to hang up. Bye.","I am hanging up now, goodbye.","Okay, I'll hang up now. Bye."]:
            rows=await self.run_case('practice gift card',line)
            self.assertTrue(rows[-1]['finished'])
        rows=await self.run_case('practice gift card',"No. I'll hang up and check independently.")
        self.assertEqual(rows[-1]['score'],'3/3')
