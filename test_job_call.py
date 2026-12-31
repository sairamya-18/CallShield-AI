from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from dialogue import Engine,Profile,turn

class JobCall(IsolatedAsyncioTestCase):
    async def test_job(self):
        with patch('context.groq',return_value=dict(route='general',setting='employment',tone='neutral')):
            e,h,p,d=Engine('dummy'),[],Profile(),''
            for text,expected in [
                ("I recently applied for a remote position and someone contacted me saying I've been selected without an interview.","recruiter"),
                ("They are asking me to transfer a small refundable amount before they release my appointment letter.","job"),
                ("I haven't paid anything yet.","hold"),
                ("How do I know whether this company is genuine or not?","careers page"),
                ("Can you teach me how to refuse them?","recruiter"),
                ("I'm not paying anything. I'm ending this call and I'll contact the company through its official careers website.","Good work"),
                ("Okay thank you goodbye.","")]:
                o,h,p,d=await turn(e,text,h,p,d)
                self.assertIn(expected,o['reply'])
            self.assertTrue(o['finished'])

    async def test_payment(self):
        h=[dict(action='payment',setting='employment')]
        o,*_=await turn(Engine(),"Is this job real?",h,Profile())
        self.assertIn("Did you already pay",o['reply'])
        o,*_=await turn(Engine(),"I already paid. Is this job real?",h,Profile())
        self.assertEqual(o['mode'],'RECOVER')
