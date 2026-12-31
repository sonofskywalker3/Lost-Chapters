using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;

namespace SoulOfChaos.Core;

/// <summary>
/// The copies of the game differ: Steam's is another version than the Microsoft Store's, whose classes this mod is
/// built against. A method that names something its game lacks cannot be run at all, and says so only when it is
/// first called: for a hook, inside the game's own call, every time.
/// </summary>
public static class GameFit
{
    private const BindingFlags Declared =
        BindingFlags.DeclaredOnly | BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static | BindingFlags.Instance;

    /// <summary>What to call <paramref name="method"/> with, each value picked by the parameter's type; null when
    /// it wants something not on offer.</summary>
    public static object?[]? Arguments(MethodBase method, IReadOnlyDictionary<Type, Func<object?>> values)
    {
        ParameterInfo[] wanted = method.GetParameters();
        return wanted.All(p => values.ContainsKey(p.ParameterType))
            ? wanted.Select(p => values[p.ParameterType]()).ToArray()
            : null;
    }

    /// <summary>The methods of <paramref name="types"/> that cannot run in this copy of the game, each with the
    /// reason. Preparing one looks up everything it names and runs nothing of it.</summary>
    public static Dictionary<MethodBase, string> Unfit(IEnumerable<Type> types)
    {
        var unfit = new Dictionary<MethodBase, string>();
        foreach (Type type in types.Where(t => !t.ContainsGenericParameters))
        {
            foreach (MethodBase method in Methods(type))
            {
                if (method.IsAbstract || method.ContainsGenericParameters || method.IsStatic && method.IsConstructor)
                {
                    continue;
                }
                try
                {
                    RuntimeHelpers.PrepareMethod(method.MethodHandle);
                }
                catch (Exception e) when (e is MissingMemberException or TypeLoadException or System.IO.FileNotFoundException)
                {
                    unfit[method] = e.Message;
                }
                catch (Exception e) when (e is NotSupportedException or ArgumentException)
                {
                    // one with no code of its own (a delegate's, a system library's): nothing to look up
                }
            }
        }
        return unfit;
    }

    /// <summary>None for a class whose methods take or give what the game lacks: nothing of it can be used, and the
    /// part that hooks it in has failed over that already.</summary>
    private static MethodBase[] Methods(Type type)
    {
        try
        {
            return type.GetMethods(Declared).Concat<MethodBase>(type.GetConstructors(Declared)).ToArray();
        }
        catch (TypeLoadException)
        {
            return Array.Empty<MethodBase>();
        }
    }
}
