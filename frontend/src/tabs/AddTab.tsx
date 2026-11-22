export function AddTab() {
  return (
    <>
      <h2>Add</h2>
      <form
        className="add-form"
        onSubmit={(e) => {
          e.preventDefault()
          // TODO: send this URL to the server
          console.log(new FormData(e.currentTarget).get('url'))
        }}
      >
        <input type="url" name="url" placeholder="Paste URL here" aria-label="URL" required />
        <button type="submit">Search</button>
      </form>
    </>
  )
}
