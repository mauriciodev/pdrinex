from rinex_reader import read_rinex

data = read_rinex("example.obs")
print(data["type"])
print(len(data.get("epochs", [])))