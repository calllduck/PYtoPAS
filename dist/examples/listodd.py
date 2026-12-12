# Program LISTODDNUMBER
print("List of Odd Number 1-100:")
print()
for num in range(1, 101):
    if (num % 2) != 0:
        oddnum = num
        print(oddnum, end=" ")
