from my_odps import my_odps
import process_excel
from collect_database import collect_database


if __name__ == '__main__':
    process_excel.process_all_excel_in_dir("../files")
