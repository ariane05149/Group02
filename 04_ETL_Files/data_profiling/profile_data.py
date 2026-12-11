import pandas as pd

books = pd.read_csv("09_Source_Data/book_transactions.csv")
rooms = pd.read_csv("09_Source_Data/room_bookings.csv")
digital = pd.concat(
    pd.read_excel("09_Source_Data/digital_usage.xlsx", sheet_name=None).values(),
    ignore_index=True)

print("=== 1. SIZE (rows, columns) ===")
print("books  :", books.shape)
print("digital:", digital.shape)
print("rooms  :", rooms.shape)

print("\n=== 2. MISSING VALUES (NULLs) ===")
print("--- books ---");   print(books.isna().sum())
print("--- digital ---"); print(digital.isna().sum())
print("--- rooms ---");   print(rooms.isna().sum())

print("\n=== 3. INCONSISTENT NAMES ===")
print("Book departments  :", sorted(books["Department"].dropna().unique()))
print("Digital faculties :", sorted(digital["Faculty"].unique()))
print("Digital res. types:", sorted(digital["ResourceType"].unique()))
print("Digital user types:", sorted(digital["UserType"].unique()))
print("Room numbers      :", sorted(rooms["RoomNumber"].unique()))
print("Time slots        :", sorted(rooms["TimeSlot"].unique()))

print("\n=== 4. DUPLICATES ===")
print("Books exact duplicate rows      :", books.duplicated().sum())
print("Books repeated TransactionID    :", books["TransactionID"].duplicated().sum())
print("Books same student+book+date    :",
      books.duplicated(["StudentID", "BookISBN", "CheckoutDate"]).sum())
print("Rooms exact duplicate rows      :", rooms.duplicated().sum())
print("Rooms repeated BookingID        :", rooms["BookingID"].duplicated().sum())

print("\n=== 5. DATE FORMATS (first 6 samples) ===")
print(books["CheckoutDate"].sample(6, random_state=1).tolist())
print(rooms["BookingDate"].sample(6, random_state=1).tolist())
print(digital["Date"].astype(str).sample(6, random_state=1).tolist())

print("\n=== 6. TEXT THAT SHOULD BE NUMBERS ===")
print("DownloadCount with commas:", digital["DownloadCount"].astype(str).str.contains(",").sum())
print("DurationHours with 'hrs' :", rooms["DurationHours"].astype(str).str.contains("hrs").sum())
