# חלק א' – Python binding לתרגיל 2 (שלבים א.9–א.17)

## הרצה

```bash
make                         # בונה את sort_lines (תוכנית ה-C המקורית) ואת libbuslines.so
make test                    # כל הטסטים (pytest)
python3 sort_lines.py name   # התוכנית בגרסת Python (גם distance / duration / frequency / test)
./sort_lines name            # תוכנית ה-C המקורית, להשוואה
```

שימוש כמודול:
```python
from bus_lines import Line, sort_lines
sort_lines([Line("4a", 100, 20, 10), Line("7", 3, 20, 15)], "distance")
```

## הקבצים ואיך הם מתחברים (שלב א.17)

| קובץ | תפקיד |
|---|---|
| `sort_bus_lines.c/.h`, ‏`test_bus_lines.c/.h`, ‏`main.c` | הקוד המקורי של תרגיל 2. **לא שונה אף תו** |
| `Makefile` | בונה את `sort_lines` עם הפקודה מה-PDF של תרגיל 2, ואת `libbuslines.so` עם `-fPIC -shared` מכל שלושת קבצי ה-C |
| `bus_lines.py` | ה-binding. מכיל `BusLine` (‏`ctypes.Structure`, זהה ל-struct ב-C), את `SortType`, ופונקציות מעטפת לכל פונקציה ב-C |
| `sort_lines.py` | מחליף **רק את שכבת הקלט/פלט** של `main`. קורא מ-stdin ומדפיס, אבל כל ההחלטות מתקבלות ב-C |
| `conftest.py` | מריץ `make` לפני הטסטים |
| `test_module.py` | בדיקות ל-`bus_lines.py`: מיון, partition, פונקציות הבדיקה של C, ולידציה, ובטיחות בגבול Python/C |
| `test_cli.py` | מריץ את `./sort_lines` ואת `sort_lines.py` על אותו קלט ובודק שה-stdout וה-exit code **זהים** |
| `CODE_REVIEW.md` | סקירת הקוד (א.15) והשיפורים (א.16) |

הזרימה של קריאה אחת:

```
sort_lines.py  ──קלט מ-stdin──►  parse_line_info  ──Line──►  bus_lines.is_valid_line ──► C: is_valid_line_info
                                                             bus_lines.sort_lines   ──► C: sort_by_type
                                                                                          ├─► bus_quick_sort ─► partition
                                                                                          └─► bus_bubble_sort
               ◄──רשימת Line ממוינת──  _from_c_array  ◄──  מערך BusLine אחרי המיון
```

`_to_c_array` מעתיק את רשימת ה-Python למערך C חדש. המיון ב-C עובד **in-place** על המערך הזה, ואז `_from_c_array` מעתיק את התוצאה בחזרה. הרשימה המקורית ב-Python לא משתנה.

## מה כל שלב הניב

| שלב | מה נעשה |
|---|---|
| א.9 | מיפוי הקוד: `sort_bus_lines.c` מכיל את המיונים (`bus_bubble_sort` לפי שם, `bus_quick_sort` + ‏`partition` לפי מפתח מספרי). ‏`test_bus_lines.c` מכיל את בדיקות `is_sorted_by_*` ו-`is_equal`. ‏`main.c` אחראי על הארגומנטים, הקלט, הוולידציה, `sort_by_type`, ההדפסה ו-`run_tests` |
| א.10 | אף קובץ C לא שונה. Python לא ממיינת שום דבר בעצמה |
| א.11 | `sort_lines.py` מחליף את הקלט/פלט של `main`. ‏`main` עצמה **לא** תורגמה ל-Python: הוולידציה (`is_valid_line_info`), בחירת המיון (`sort_by_type`) ומצב test (`run_tests`) נקראים מה-C |
| א.12 | `gcc -Werror -Wall -Wextra -Wvla -std=c99 -fPIC -shared sort_bus_lines.c test_bus_lines.c main.c -o libbuslines.so` |
| א.13 | `BusLine` ב-ctypes, ומעטפות ל-`bus_bubble_sort`, ‏`bus_quick_sort`, ‏`partition`, ‏`get_key`, ‏`is_sorted_by_*`, ‏`is_equal`, ‏`is_valid_line_name`, ‏`is_valid_line_info`, ‏`sort_by_type`, ‏`run_tests` |
| א.14 | 194 טסטים: מיון לפי שם/מרחק/משך/תדירות, קלט לא תקין לכל שדה כולל ערכי הגבול, מקרי קצה (ריק, איבר אחד, ממוין, הפוך, כל הערכים שווים), 200 קלטים אקראיים לכל מצב, והשוואה מלאה לתוכנית ה-C על 18 קלטים × 5 מצבים |
| א.15–א.16 | ראו `CODE_REVIEW.md` |
| א.17 | הטבלה למעלה, ו-`make test` → ‏194 passed |

## נקודות שכדאי להבין לפני ההגשה

- **מצביע לאיבר האחרון**: פונקציות תרגיל 2 מקבלות `end` שמצביע **על** האיבר האחרון, ולא אחריו. לכן ה-wrapper מעביר `start + (n - 1)`. זה מחושב ב-`_ptr`: ‏`addressof(arr) + i * sizeof(BusLine)`, בדיוק כמו `start + i` ב-C.
- **`sizeof(BusLine)` הוא 36**: ‏21 בתים לשם, 3 בתי padding כדי ש-`distance` יתחיל בכתובת שמתחלקת ב-4, ועוד ‎3×4 בתים ל-int-ים. ‏ctypes מחשב את ה-padding הזה בדיוק כמו gcc, ולכן חשוב שסדר השדות ב-`_fields_` יהיה זהה ל-struct.
- **`partition` מחזיר מצביע**, ‏`BusLine *`. כדי להפוך אותו לאינדקס ב-Python עושים חיסור מצביעים: `(addressof(pivot) - addressof(arr)) // sizeof(BusLine)`.
- **`main.c` בתוך הספרייה**: גם הפונקציה `main` נכנסת ל-`.so`, אבל אף אחד לא קורא לה. ככה Python יכולה להשתמש בפונקציות העזר של `main.c` בלי לשכפל אותן.
