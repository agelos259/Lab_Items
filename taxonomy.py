"""Install category/subcategory labels, without importing or modifying items."""
import json
from pathlib import Path
from queries import get_or_create_category, get_or_create_subcategory


def install_taxonomy(conn):
    taxonomy=json.loads(Path(__file__).with_name('taxonomy.json').read_text(encoding='utf-8'))
    for category,subcategories in taxonomy.items():
        parent=get_or_create_category(conn,category)
        for sub in subcategories:
            get_or_create_subcategory(conn,parent,sub)
