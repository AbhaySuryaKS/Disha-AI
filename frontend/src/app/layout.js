import '@fontsource-variable/source-serif-4'
import '@fontsource/mukta/400.css'
import '@fontsource/mukta/600.css'
import '@fontsource/mukta/700.css'
import './globals.css'
import { Toaster } from 'sonner'
import { SessionProvider } from '@/lib/session'
import Navbar from '@/components/Navbar'
import AuthGate from '@/components/AuthGate'

export const metadata = {
  title: 'DISHA AI',
  description: 'A personal CA that lives on your own financial data',
}

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>
        <SessionProvider>
          <div className="shell">
            <Navbar />
            <main className="main">
              <AuthGate>{children}</AuthGate>
            </main>
          </div>
          <Toaster position="bottom-right" richColors />
        </SessionProvider>
      </body>
    </html>
  )
}
