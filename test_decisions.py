import unittest
from decision_engine import conversation, decide

class TestPolicy(unittest.TestCase):
    def test_question(self):
        self.assertEqual([decide('Yes',q)['mode'] for q in ['unknown','safe','payment']],
                         ['CLARIFY','PRACTICE','RECOVER'])
    def test_exposure(self):
        self.assertEqual([s['action'] for s in conversation("They sent me an OTP","Yes","No")],
                         ['received','secret','secure'])
    def test_correction(self):
        self.assertEqual([s['mode'] for s in conversation('I already paid',"Sorry I didn't pay")],
                         ['RECOVER','PREVENT'])
    def test_refusal(self):
        self.assertEqual([s['action'] for s in conversation("They want my OTP","No","Yes","I'll hang up")],
                         ['code','safe','practice','done'])
    def test_stop(self):
        self.assertEqual(len(list(conversation('stop','Yes'))),1)
    def test_practice(self):
        self.assertEqual(decide('Can we simulate a call?')['mode'],'PRACTICE')
    def test_mixed(self):
        self.assertEqual(decide('I gave them my password but I did not pay')['action'],'secret')
    def test_ambiguous(self):
        for t in ["Your bank account will be blocked today.","Your order has been delivered successfully."]:
            self.assertEqual(decide(t)['mode'],'CLARIFY')
    def test_no_cross_call(self):
        list(conversation('I shared my OTP'))
        self.assertEqual(next(conversation('yes'))['mode'],'CLARIFY')
    def test_hypothetical(self):
        self.assertNotEqual(decide("What if I paid them?")['mode'],'RECOVER')
    def test_practice_interrupted(self):
        self.assertEqual(decide('Wait I already sent money','practice')['mode'],'RECOVER')
    def test_payment_words(self):
        self.assertEqual(decide("I paid them two thousand rupees for the job")['mode'],'RECOVER')
