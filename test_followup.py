import unittest
from unittest.mock import patch
from natural_voice import Voice,check_words
from regional import Profile

TURNS=["I received a call saying my parcel was intercepted by customs.",
       "They said there were illegal items inside and threatened to arrest me",
       "But I haven't ordered anything recently. How could this happen?",
       "hey want me to transfer money to prove my innocence.",
       "Why would someone pretend to be a police officer?",
       "I'm scared. What should I do?"]
def reply(s):return dict(topic='general',speech=s)
class Followups(unittest.IsolatedAsyncioTestCase):
    async def replay(self,responses):
        v,h,p,d=Voice('dummy'),[],Profile(),''
        rows=[]
        with patch('natural_voice.generate',side_effect=responses) as g:
            for t in TURNS:
                o,h,p,d=await v.answer(t,h,p,d)
                v.commit(o)
                rows.append(o)
            self.assertEqual(g.await_count,5)
        self.assertIn('parcel',rows[2]['reply'].lower())
        self.assertNotIn('?',rows[2]['reply'])
        self.assertIn('fear',rows[4]['reply'].lower())
        self.assertNotIn('?',rows[4]['reply'])
        self.assertEqual(h[-1]['action'],'payment')
        self.assertIn('Hang up',rows[5]['reply'])
        self.assertIn('money left',rows[5]['reply'])
        for word,action in [('yes','loss'),('no','safe')]:
            result,*_=await v.answer(word,h,p,d)
            self.assertEqual(result['action'],action)
        return rows

    async def test_rejected(self):
        rows=await self.replay([reply('Send money now.')]*5)
        self.assertTrue(all('safety language' in o['engine'] for o in rows[:5]))

    async def test_pasted_outputs(self):
        rows=await self.replay([reply(t) for t in [
          "They likely want a payment or personal details to release the parcel. Verify the claim by checking the official carrier website or calling their customer service number.",
          "The threat of arrest can make it harder to think clearly.",
          "Your claim that you didn't order anything raises doubt about the legitimacy of the call. Verify the shipment status directly with the official carrier, not the caller.",
          "A demand for money to prove innocence is a pressure tactic.",
          "Impersonating police can make people obey out of fear."]])
        self.assertNotIn('likely',rows[0]['reply'])
        self.assertNotIn('Your claim',rows[2]['reply'])
        self.assertIn('generated',rows[4]['engine'])
    async def test_network_failure(self):
        await self.replay([TimeoutError() for _ in range(5)])
    async def test_other_incident(self):
        v=Voice('')
        h=[dict(action='code',setting='bank')]
        o,h,p,d=await v.answer('Why would someone impersonate the government?',h,Profile())
        self.assertEqual(h[-1]['action'],'code')
        o,h,p,d=await v.answer('Yes',h,p)
        self.assertEqual(o['mode'],'RECOVER')
    def test_contrast(self):
        self.assertTrue(check_words("Don't send money.",[])[0])
        for s in ['Send money now.',"Don't send money. Pay the fee instead.",'A payment can prove your innocence.','Call 12345 now.']:
            self.assertFalse(check_words(s,[])[0])
