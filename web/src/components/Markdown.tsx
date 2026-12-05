import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { safeUrl } from '../lib/safeUrl'

/**
 * Renders the agent's answer as Markdown (lists, bold, tables via remark-gfm).
 *
 * The answer is untrusted: the model writes it after reading posting text, which anyone can write. So:
 * raw HTML is dropped (skipHtml), images are never loaded (an image URL could leak data to a stranger's
 * server), and only https links become links, opened in a new tab without access to this page.
 */
const components: Components = {
  a: ({ href, children }) => {
    const url = safeUrl(href)
    return url ? <a href={url} target="_blank" rel="noopener noreferrer" className="link">{children}</a> : <span>{children}</span>
  },
}

export default function Markdown({ text }: { text: string }) {
  return (
    <div className="markdown">
      <ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml disallowedElements={['img']} components={components}>
        {text}
      </ReactMarkdown>
    </div>
  )
}
