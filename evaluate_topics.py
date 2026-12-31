"""Report topic classification on synthetic development data. No calls or network."""
import csv
from collections import Counter
from classifier import ROOT, predict, weights

def main():
    right=Counter()
    total=Counter()
    with (ROOT/'data'/'challenge.csv').open(encoding='utf-8-sig') as source:
        for case in csv.DictReader(source):
            target=case['topic']
            scores=predict(case['text'])
            result=max(scores,key=scores.get)
            total[target]+=1
            if target==result:
                right[target]+=1
            else:
                print('Missed:',case['text'],'| expected',target,'| predicted',result)
    for label in weights()['labels']:
        print(f'{label:12} {right[label]}/{total[label]}')
    print('Synthetic topic classification:',sum(right.values()),'of',sum(total.values()))
    print('This measures the isolated topic suggestion on authored examples only.')

if __name__=='__main__':main()
