"""Offline round-trip tests, including validation, matching and rollback."""
from pathlib import Path
import sys, types, unittest
from unittest.mock import patch
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
if 'streamlit' not in sys.modules:
    sys.modules['streamlit']=types.ModuleType('streamlit')
if 'psycopg2' not in sys.modules:
    pg=types.ModuleType('psycopg2'); pg.__path__=[]
    pg.extras=types.ModuleType('psycopg2.extras'); pg.errors=types.ModuleType('psycopg2.errors')
    sys.modules.update({'psycopg2':pg,'psycopg2.extras':pg.extras,'psycopg2.errors':pg.errors})
from snapshot_import import ITEM_COLS, parse_workbook, preview, apply_import
from export_service import build_workbook, build_inventory_excel
import pandas as pd


def fixture():
    row=dict.fromkeys(ITEM_COLS)
    row.update({'ID':'LAB-003','Item Name':'PLA spool','Category':'FILAMENT','Subcategory':'PLA',
        'Qty':3,'Condition':'Available','Location':'Lab A','Assigned To':'Person','Project':'Project A','Unit (ex VAT)':12.5})
    return {'Items':[row],'Categories':[{'ID':99,'Category':'FILAMENT'}],
        'Subcategories':[{'Category':'FILAMENT','Subcategory':'PLA','ID':12}], 'Locations':[{'ID':444,'Location':'Lab A'}],
        'Projects':[{'ID':55,'Project':'Project A','Grant Code':'G','Status':'Active'}],
        'Users':[{'ID':99,'Name':'Person','Role':'Researcher','Email':'a@example.test'}]}


class Cursor:
    def __init__(self,row=None): self.row=row
    def fetchone(self): return self.row


class Conn:
    def __init__(self,fail=False): self.fail=fail; self.calls=[]; self.committed=False; self.rolled=False
    def execute(self,sql,params=()):
        assert sql.count('?')==len(params),(sql,params)
        self.calls.append((sql,params))
        if 'INSERT INTO projects' in sql: return Cursor({'project_id':7})
        if 'INSERT INTO users' in sql: return Cursor({'user_id':8})
        if 'INSERT INTO items' in sql and self.fail: raise RuntimeError('simulated fail')
        return Cursor()
    def commit(self): self.committed=True
    def rollback(self): self.rolled=True
    def close(self): pass


class TestSnapshot(unittest.TestCase):
    def setUp(self): self.data=fixture(); self.blob=build_workbook(self.data); self.file=parse_workbook(self.blob)
    def test_roundtrip_new_and_ids(self):
        p=preview(self.file,{})
        self.assertEqual(len(p['problems']),0)
        self.assertEqual(p['actions'][0]['row']['Qty'],3)
        self.assertEqual(p['actions'][0]['action'],'new')
        self.assertEqual(len(p['lookups']),5)
        self.assertTrue(all(r['ID'] is None for _,_,r in p['lookups']))
    def test_unchanged_update_and_missing(self):
        db=fixture(); db['Items'][0].update(_user_id=99,_project_id=55,_version=1)
        db['Items'].append({'ID':'LAB-999'})
        self.assertEqual(preview(self.file,db)['actions'][0]['action'],'unchanged')
        db['Items'][0]['Qty']=2
        p=preview(self.file,db)
        self.assertEqual(p['actions'][0]['action'],'update'); self.assertEqual(p['actions'][0]['fields'],['Qty'])
        self.assertEqual(len(p['actions']),1)
    def test_invalid_missing_ambiguous_duplicate(self):
        db=fixture(); db['Users'].append({'ID':100,'Name':'Person','Role':'Other','Email':'b@example.test'})
        self.assertIn('ambiguous',preview(self.file,db)['problems'][0]['Problem'])
        for field,value in [('Location',None),('Condition','Invalid'),('Qty',0),('Unit (ex VAT)','abc')]:
            f=parse_workbook(self.blob); f['Items'][0][field]=value
            self.assertEqual(len(preview(f,{})['problems']),1)
        self.file['Items'].append(dict(self.file['Items'][0]))
        self.assertEqual(len(preview(self.file,{})['problems']),2)
    def test_schema_and_inventory(self):
        with self.assertRaisesRegex(ValueError,'missing columns'):
            parse_workbook(build_inventory_excel(pd.DataFrame([{'ID':'LAB-001'}])))
        f=parse_workbook(build_inventory_excel(pd.DataFrame(self.data['Items'])))
        self.assertFalse(f['full']); self.assertEqual(len(preview(f,self.data)['problems']),0)
    def test_duplicate_and_stale_preview(self):
        plan=preview(self.file,{})
        conn=Conn()
        original=conn.execute
        def duplicate(sql,params=()):
            if 'SELECT import_id FROM import_log' in sql: return Cursor({'import_id':42})
            return original(sql,params)
        conn.execute=duplicate
        with patch('db.get_connection',return_value=conn):
            with self.assertRaisesRegex(ValueError,'already imported'):
                apply_import(self.blob,'test.xlsx','admin',plan)
        self.assertTrue(conn.rolled); self.assertFalse(conn.committed)
        conn=Conn()
        with patch('db.get_connection',return_value=conn), patch('snapshot_import.DB_snapshot',return_value=fixture()):
            with self.assertRaisesRegex(ValueError,'changed since preview'):
                apply_import(self.blob,'test.xlsx','admin',plan)
        self.assertTrue(conn.rolled); self.assertFalse(conn.committed)

    def test_transaction(self):
        plan=preview(self.file,{})
        for fail in (False,True):
            conn=Conn(fail)
            with patch('db.get_connection',return_value=conn), patch('snapshot_import.DB_snapshot',return_value={k:[] for k in ('Items','Users','Projects','Locations','Categories','Subcategories')}), patch('queries.get_or_create_location',return_value=1), patch('queries.get_or_create_category',return_value=2), patch('queries.get_or_create_subcategory',return_value=3):
                if fail:
                    with self.assertRaisesRegex(RuntimeError,'simulated'): apply_import(self.blob,'test.xlsx','admin',plan)
                    self.assertTrue(conn.rolled); self.assertFalse(conn.committed)
                else:
                    self.assertEqual(apply_import(self.blob,'test.xlsx','admin',plan),1); self.assertTrue(conn.committed)
                    self.assertTrue(any('INSERT INTO import_log' in sql for sql,_ in conn.calls))
                    insert=next(params for sql,params in conn.calls if 'INSERT INTO items' in sql)
                    self.assertEqual(insert[0],'LAB-003')

if __name__=='__main__': unittest.main(verbosity=2)
