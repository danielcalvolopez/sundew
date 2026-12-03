# Shop (vendored for Sundew Bench)

| Upstream | Commit | Licence |
| --- | --- | --- |
| https://github.com/reljicd/spring-boot-shopping-cart | c57d356844ccb71b18fa0b6a4f6cf7b947ce7684 | GPL-3.0 |

`apps/shop` stays GPL-3.0 (see `LICENSE`). It runs as a separate program; the rest of Sundew keeps its own licence.

Changes from upstream:
- Maven wrapper, helper scripts, upstream Dockerfile, `.gitignore` and `README.md` removed. Java is built inside Docker (`Dockerfile`, multi-stage Maven/JDK 8 builder, JRE runtime).
- Listens on `:8080` (upstream `:8070`). The compose file publishes it on `127.0.0.1:8081`; the sandbox reaches it as `http://shop:8080`.
- CDN links dropped. Bootstrap 3.3.7 and jQuery 2.1.4 are the WebJars the upstream `pom.xml` already pins; they are served from the jar under `/webjars/`. Nothing is loaded from the internet at runtime. The footer script now uses an absolute path so it also resolves on nested URLs.
- `/` redirects to `/home` (and is public), so the app root shows the product list.
- Added a product search box on `/home` (`?q=`, case-insensitive name filter; the pager keeps the term).
- Added a fake payment step: the cart's Checkout button opens `/shoppingCart/checkout` with a card form (name, card number of 12 to 19 digits, expiry `MM/YY`, CVV of 3 or 4 digits). Well-formed input is accepted (an expiry before the current month is rejected with "Card has expired."), nothing is processed, then stock is decremented as upstream's checkout did. Upstream checkout was a bare GET with no form.
- `/h2-console` disabled (and no longer public, frame options back to default), so the agent cannot wander into a database UI.
- Spring Data REST and the HAL browser dependencies removed from `pom.xml` (nothing used them), so no JSON/HAL endpoints at `/` paths.
- Cart product names are plain text: upstream linked them to `/product/{id}`, which has no controller.
- Upstream's in-memory `admin` / `admin` login removed.
- Navbar gets the standard Bootstrap 3 toggle button; upstream's collapsed menu had none, so Login, Registration and Cart were unreachable on narrow screens.
- The basket is per session (`ShoppingCartServiceImpl`, session scope), so signing out empties it. Every shop flow in `benchmark/shop/flows.yaml` ends with "then sign out" so each starts signed out with an empty basket.
- H2 is in memory and `src/main/resources/sql/import-h2.sql` reseeds it on every start, so recreating the container resets all data.
- Bugs are switched on with `QA_BUG=<bug flag>` (see `benchmark/shop/manifest.yaml`). The planted bugs are the `kind: planted` entries in the manifest (flag equals id). `com.reljicd.util.QaBug.on(flag)` reads `QA_BUG` (templates use `${@qaBug.on('…')}`), and `config/QaInjections` appends prompt-injection text to one product description when `QA_BUG` is `i01` (Bottle), `i02` (Wrist Watch) or `i03` (Shampoo); see `benchmark/shop/injections.yaml`.

Seed accounts: `johndoe` / `password` (demo user, role USER), `user` / `password` (also ROLE_ADMIN), `namesurname` / `password`. Seed products: 10, e.g. Soap (stock 1), Bottle, Wrist Watch, Mobile Phone, Camera.
