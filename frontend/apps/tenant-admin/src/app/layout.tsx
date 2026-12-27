import "./globals.css";
import "../../../../packages/ui/pagination.css";
import "./operations.css";
import "./product-workspace.css";

export default function Layout({children}:{children:React.ReactNode}) {
  return <html lang="en"><body>{children}</body></html>;
}
