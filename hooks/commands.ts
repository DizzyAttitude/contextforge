import type { Register } from 'claude-code'

// Claude Code usually finds /contextforge:merge when you type /merge. These short names put it in the menu,
// and cover sessions that were open before the plugin was installed.
const SHORT = {
  merge: 'Bring decisions from another branch or chat into this one',
  compare: 'Show what this chat and another branch decided differently',
  bisect: 'Find the message where the plan went wrong',
}

export const register: Register = (on) => {
  on('session.start', async ($, e, next) => {
    for (const [name, description] of Object.entries(SHORT)) {
      try {
        await $.command.register({ name, description, argumentHint: '[chat name]' })
      } catch {
        // Another command has this name. The long name still works.
      }
    }
    return next(e)
  })
  for (const name of Object.keys(SHORT)) {
    on('command.run', { command: name }, ($, e) => {
      // Not awaited: it runs as soon as this command has finished. If the long command is not known yet,
      // the model is asked directly.
      void $.command
        .run({ command: `contextforge:${name}`, args: e.args })
        .catch(() => $.prompt.submit({ text: `Use the contextforge:${name} skill. What I typed after /${name}: "${e.args}"`, asUser: true }))
        .catch(() => $.ui.toast(`Type /contextforge:${name} instead.`))
      return { text: `Starting. If nothing happens, type /contextforge:${name}`, isTextDisplayOnly: true }
    })
  }
}
