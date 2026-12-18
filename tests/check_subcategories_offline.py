"""Offline tests: no network or PostgreSQL connection. Use real pandas/XLSX I/O."""
import io
import json
import pathlib
import sys
import types
import unittest
from unittest.mock import patch
import pandas as pd

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
# The application's DB/UI dependencies are intentionally stubbed for this
# offline test, never for the running application.
if 'streamlit' not in sys.modules:
    st=types.ModuleType('streamlit')
    st.session_state={'authenticated':True,'auth_role':'admin'}
    sys.modules['streamlit']=st
if 'psycopg2' not in sys.modules:
    pg=types.ModuleType('psycopg2'); pg.__path__=[]
    extras=types.ModuleType('psycopg2.extras'); extras.Json=lambda x:x
    errors=types.ModuleType('psycopg2.errors')
    pg.extras=extras; pg.errors=errors
    sys.modules.update({'psycopg2':pg,'psycopg2.extras':extras,'psycopg2.errors':errors})
import import_service as imp
import inventory
import taxonomy

class Cursor:
    def __init__(self,row=None): self.row=row
    def fetchone(self): return self.row
    def fetchall(self): return [] if self.row is None else [self.row]

class Conn:
    def __init__(self):
        self.calls=[]; self.committed=False; self.rolled=False
    def execute(self,sql,params=()):
        self.calls.append((sql,params))
        assert sql.count('?')==len(params),(sql,params)
        if 'FROM import_log WHERE' in sql: return Cursor()
        if 'RETURNING import_id' in sql: return Cursor({'import_id':1})
        if 'RETURNING batch_id' in sql: return Cursor({'batch_id':1})
        if 'INSERT INTO projects' in sql: return Cursor({'project_id':7})
        if 'SELECT category_name FROM' in sql: return Cursor({'category_name':'FILAMENT'})
        if 'SELECT category_id,subcategory_id FROM' in sql: return Cursor({'category_id':1,'subcategory_id':3})
        if 'SELECT subcategory_id FROM' in sql: return Cursor({'subcategory_id':2} if params==(2,2) else None)
        return Cursor()
    def commit(self): self.committed=True
    def rollback(self): self.rolled=True
    def close(self): pass

class TestHierarchy(unittest.TestCase):
    def test_excel_aliases_and_parent_requirement(self):
        out=io.BytesIO()
        pd.DataFrame([{'ΜΟΝΤΕΛΟ':'PLA spool','ΕΙΔΟΣ':'FILAMENT','ΥΠΟΚΑΤΗΓΟΡΙΑ':'PLA','ΠΟΣΟΤΗΤΑ':'2','ΤΟΠΟΘΕΣΙΑ':'Demo Lab','TIMH TEMAXIOY ΧΩΡΙΣ ΦΠΑ':'-'}]).to_excel(out,index=False,sheet_name='Demo')
        df,_=imp._load_sheet(out.getvalue(),'Demo',0)
        self.assertEqual(df.iloc[0]['excel_subcategory'],'PLA')
        self.assertEqual(df.iloc[0]['quantity'],'2')
        self.assertEqual(imp.validate_sheet(df),[])
        df['excel_category']=None
        self.assertTrue(any('Subcategory requires' in x for x in imp.validate_sheet(df)))

    def test_import_persists_parent_and_subcategory(self):
        conn=Conn()
        df=pd.DataFrame([{'item_name':'PLA spool','excel_category':'FILAMENT','excel_subcategory':'PLA','location_name':'Demo Lab','quantity':2}])
        with patch.object(imp,'get_connection',return_value=conn), patch.object(imp,'get_or_create_category',return_value=1), patch.object(imp,'get_or_create_subcategory',return_value=9) as sub, patch.object(imp,'get_or_create_location',return_value=1), patch.object(imp,'get_next_lab_id',side_effect=['LAB-001','LAB-002']):
            self.assertEqual(imp.import_sheet(b'fictional','demo.xlsx','Demo',df,1,'test'),(2,0))
            sub.assert_called_once_with(conn,1,'PLA')
        inserts=[params for sql,params in conn.calls if 'INSERT INTO items(' in sql]
        self.assertEqual(len(inserts),2)
        self.assertTrue(all(x[4]==9 for x in inserts))
        self.assertTrue(conn.committed)

    def test_reparent_clears_old_child(self):
        conn=Conn()
        with patch.object(inventory,'get_connection',return_value=conn):
            inventory.update_items(['LAB-001'],{'category_id':2})
        update=next((sql,params) for sql,params in conn.calls if sql.startswith('UPDATE items SET'))
        self.assertIn('subcategory_id=?',update[0]); self.assertIn(None,update[1])

    def test_invalid_subcategory_rejected(self):
        conn=Conn()
        with patch.object(inventory,'get_connection',return_value=conn):
            with self.assertRaises(ValueError):
                inventory.update_items(['LAB-001'],{'subcategory_id':9})
        self.assertTrue(conn.rolled)

    def test_taxonomy(self):
        mapping=json.loads((ROOT/'taxonomy.json').read_text(encoding='utf-8'))
        self.assertEqual(len(mapping),31)
        self.assertEqual(sum(map(len,mapping.values())),141)
        self.assertIn('PLA',mapping['FILAMENT'])
        self.assertIn('GPU',mapping['PC PART'])

    def test_preview_defaults_preserve_existing(self):
        source=pd.DataFrame([{'item_name':'Spool','excel_category':'FILAMENT','excel_subcategory':'PLA','location_name':'Shelf'},
                             {'item_name':'Other','excel_category':'FILAMENT','excel_subcategory':'FLEX','location_name':None}])
        prepared=imp.apply_defaults(source,{'location_name':'Unknown','project_name':'PEP-PSMART'})
        self.assertEqual(prepared['location_name'].tolist(),['Shelf','Unknown'])
        self.assertTrue(pd.isna(source.iloc[1]['location_name']))
        cols=imp.preview_columns(prepared).columns.tolist()
        self.assertEqual(cols[:3],['Item Name','Category','Subcategory'])
        self.assertEqual(imp.suggested_project_name('Αντίγραφο του PEP-PSMART'),'PEP-PSMART')
        self.assertEqual(imp.validate_sheet(prepared),[])

    def test_create_project_inside_import_transaction(self):
        conn=Conn()
        df=pd.DataFrame([{'item_name':'Spool','location_name':'Unknown'}])
        with patch.object(imp,'get_connection',return_value=conn), patch.object(imp,'get_or_create_location',return_value=1), patch.object(imp,'get_next_lab_id',return_value='LAB-010'):
            self.assertEqual(imp.import_sheet(b'fictional','demo.xlsx','Demo',df,None,'test',create_project_name='New project'),(1,0))
        self.assertTrue(conn.committed)
        self.assertTrue(any('INSERT INTO projects' in sql for sql,_ in conn.calls))
        insert=next(params for sql,params in conn.calls if 'INSERT INTO items(' in sql)
        self.assertEqual(insert[-4],7)

    def test_quantity_expansion_preserves_total_and_distinct_serials(self):
        row={'unit_price_ex_vat':10,'unit_price_inc_vat':12,'total_price_ex_vat':30,'total_price_inc_vat':36}
        self.assertEqual(imp.expanded_prices(row,3),[10,12,10,12])
        self.assertEqual(imp.expanded_serials('ABC\nDEF\nGHI',3),['ABC','DEF','GHI'])
        self.assertEqual(imp.expanded_serials('-',2),[None,None])
        self.assertEqual(imp.expanded_serials('Barcode',2),['Barcode','Barcode'])

if __name__=='__main__':
    unittest.main(verbosity=2)
