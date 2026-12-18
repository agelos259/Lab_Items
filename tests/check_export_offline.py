"""Verify the runtime Excel export without a database or user data."""
from io import BytesIO
from pathlib import Path
import sys
import unittest
import pandas as pd
from openpyxl import load_workbook

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from export_service import build_inventory_excel


class TestExport(unittest.TestCase):
    def test_inventory_snapshot(self):
        source = pd.DataFrame([
            {'ID':'LAB-010', 'Item Name':'=Literal name', 'Category':'FILAMENT',
             'Subcategory':'PLA', 'S/N':'00001234', 'Qty':1, 'Location':'Unknown',
             'Unit (ex VAT)':'12.3456','Total (ex VAT)':'12.3456'},
            {'ID':'LAB-011', 'Item Name':'Εξοπλισμός','Category':'PC PART',
             'Subcategory':'GPU','S/N':'—','Qty':1,'Location':'Lab',
             'Unit (ex VAT)':'—','Total (ex VAT)':'0'},
        ])
        for records in (source,source[source['Category']=='FILAMENT']):
            wb=load_workbook(BytesIO(build_inventory_excel(records)),data_only=False)
            ws=wb['Inventory']
            self.assertEqual(ws.max_row,len(records)+1)
            self.assertEqual([c.value for c in ws[1]], source.columns.tolist())
            self.assertEqual(ws['B2'].value,'=Literal name')
            self.assertEqual(ws['B2'].data_type,'s')
            self.assertEqual(ws['E2'].value,'00001234')
            self.assertEqual(ws['H2'].value,12.3456)
            self.assertEqual(ws['F2'].value,1)
            self.assertEqual(ws['D2'].value,'PLA')
            self.assertEqual(ws.tables['InventoryItems'].ref,f'A1:I{len(records)+1}')
            if len(records)==2:
                self.assertIsNone(ws['H3'].value)
                self.assertEqual(ws['I3'].value,0)
        self.assertEqual(source.iloc[0]['Unit (ex VAT)'],'12.3456')

    def test_empty_snapshot(self):
        wb=load_workbook(BytesIO(build_inventory_excel(pd.DataFrame(columns=['ID','Category']))))
        self.assertEqual(wb.active.max_row,1)
        self.assertEqual(wb.active['A1'].value,'ID')


if __name__=='__main__':
    unittest.main(verbosity=2)
