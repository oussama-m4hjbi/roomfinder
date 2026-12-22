from scrapling.fetchers import Fetcher

page = Fetcher.get("https://books.toscrape.com/", impersonate="chrome")
print("status:", page.status)
books = page.css("article.product_pod")
print("books on page:", len(books))
for b in books[:5]:
    title = b.css("h3 a::attr(title)").get()
    price = b.css(".price_color::text").get()
    stock = b.css(".availability::text").getall()
    print(f"- {title} | {price} | {''.join(stock).strip()}")
# find_similar demo: grab one book, ask Scrapling for siblings like it
first = books[0]
print("similar elements found:", len(first.find_similar()))
