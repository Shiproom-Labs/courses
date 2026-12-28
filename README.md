# Shiproom courses

Free, practical courses for people who build software with AI, from [Shiproom](https://www.shiproom.com).

## Software Architecture Field Guide

Two people book the last seat in a class. Both get a receipt. The page looks perfect. Which part of the system should have stopped that?

- **[Read the guide (PDF)](software-architecture/Software-Architecture-Field-Guide.pdf)**: 12 architecture patterns, when to use each one and how each one fails
- **[Get the lab](software-architecture/last_seat_lab.py)**: sell the last seat twice, then see what stops it

The lab is one file. It needs Python 3.9 or later, and no packages or account.

```sh
python3 software-architecture/last_seat_lab.py unsafe   # two people get one seat
python3 software-architecture/last_seat_lab.py safe     # the corrected version
```

## License

- **Code:** [MIT](LICENSE-CODE.txt). Use it however you like.
- **PDFs:** [CC BY-NC-ND 4.0](LICENSE-PDF.txt). Share them freely with credit to Shiproom, but please don't sell or change them.
