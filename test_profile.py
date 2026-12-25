import datetime as dt
import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from github_data import fetch
from render import calendar_grid, generate, paint, route, streaks

SNAPSHOT = dict(counts=([6]*6+[0])*15+[5]*5+[0]+[5]*2+[0]*255+[2,2], day='2026-12-25', commits=493, opened=39, reviews=19, repos=20, languages={'C':100})
NOW = dt.datetime(2026,12,25,13,tzinfo=dt.timezone.utc)


def response(cursor=None):
    daily = [dict(date=(NOW.date()-dt.timedelta(days=369-i)).isoformat(),contributionCount=v)
             for i,v in enumerate(SNAPSHOT['counts'])]
    cal = dict(totalContributions=579,weeks=[dict(contributionDays=daily[i:i+7]) for i in range(0,370,7)])
    year = dict(totalCommitContributions=493,totalPullRequestContributions=39,totalPullRequestReviewContributions=19)
    def repo(fork,size):
        return dict(isFork=fork,languages=dict(edges=[dict(node=dict(name='C++'),size=size)],
                                              pageInfo=dict(hasNextPage=False)))
    repos = dict(totalCount=3,nodes=[repo(False,15)] if cursor else [repo(True,999),repo(False,35)],
                 pageInfo=dict(hasNextPage=not cursor,endCursor='page2'))
    return dict(data=dict(user=dict(year=year,recent=dict(contributionCalendar=cal),repositories=repos)))


class Checks(unittest.TestCase):
    def test_pagination(self):
        calls=[]
        def mock(v):
            calls.append(v)
            return response(v['cursor'])
        data=fetch('test',NOW,mock)
        self.assertEqual([c['cursor'] for c in calls],[None,'page2'])
        self.assertEqual(data['languages'],{'C++':50})
        self.assertEqual(data['repos'],3)
        self.assertEqual(data['counts'],SNAPSHOT['counts'])
        self.assertEqual(calls[0]['start'],'2026-01-01T00:00:00Z')

    def test_errors(self):
        for bad in [dict(errors=[{}]),dict(data=dict(user=None)),{}]:
            with self.assertRaises(ValueError):
                fetch('test',NOW,lambda _:bad)
        with self.assertRaises(ValueError):
            fetch('test',NOW,lambda _:response())
        bad=response()
        bad['data']['user']['recent']['contributionCalendar']['totalContributions']=0
        with self.assertRaises(ValueError):
            fetch('test',NOW,lambda _:bad)

    def test_streaks(self):
        self.assertEqual(streaks(SNAPSHOT['counts']),(2,6))
        self.assertEqual(streaks([1,1,0]),(2,2))
        self.assertEqual(streaks([1,1,0,0]),(0,2))
        self.assertEqual(streaks([0]*365),(0,0))

    def test_calendar_paths(self):
        rng=random.Random(3)
        for k in range(366):
            day=dt.date(2024,1,1)+dt.timedelta(days=k)
            for counts in [[0]*365,[1]*366,[rng.randrange(5)==0 for _ in range(365)]]:
                first,grid=calendar_grid(day,counts)
                self.assertEqual(first.weekday(),6)
                points=route(grid)
                self.assertTrue(all(0<=i<len(grid) for i in points))
                self.assertEqual(len(set(points)),len(points))
                self.assertTrue({i for i,v in enumerate(grid) if v}<=set(points))
                self.assertTrue(all(abs(a//7-b//7)+abs(a%7-b%7)==1 for a,b in zip(points,points[1:])))

    def test_api_to_gif(self):
        data=fetch('test',NOW,lambda v:response(v['cursor']))
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            generate(data,root)
            self.assertIn('579 contributions across 99 active days',(root/'README.md').read_text())
            with Image.open(root/'desktop.gif') as gif:
                self.assertEqual(gif.size,(900,1392))
                self.assertEqual(gif.info['loop'],0)
                first=gif.convert('RGB')
                gif.seek(25)
                self.assertNotEqual(first.tobytes(),gif.convert('RGB').tobytes())
            previous=(root/'desktop.gif').read_bytes()
            with patch('render.animate',side_effect=RuntimeError('interrupted')),self.assertRaises(RuntimeError):
                generate(data,root)
            self.assertEqual(previous,(root/'desktop.gif').read_bytes())
            data['counts'][-1]+=1
            generate(data,root)
            self.assertIn('580 contributions',(root/'README.md').read_text())
            self.assertNotEqual(previous,(root/'desktop.gif').read_bytes())

    def test_empty_calendar_and_long_names(self):
        paint(dict(SNAPSHOT,day='2028-02-29',counts=[0]*366,languages={'Very long language name here':10}))
