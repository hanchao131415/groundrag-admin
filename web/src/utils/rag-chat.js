export function shouldShowEmptyChatResult({ failed, answer, sourceCount }) {
  return !failed && !answer && sourceCount === 0
}
